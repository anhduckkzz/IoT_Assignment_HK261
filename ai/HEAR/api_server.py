"""HEAR API on the gateway (port 3002): devices, assistant, AI result, dashboard data.

Runs next to the local MQTT broker. No database: all state is kept in RAM.

  GET  /api/runtime/status, /api/devices/status   live sensors, devices, AI result
  POST /api/devices/{target}/state  {"state": bool}   setStateFAN / RGB
  POST /api/rpc  {"method", "params"}               raw RPC to the board
  POST /api/sensors/{sensor}/value  {"value"}       simulator override (MODE=sim)
  POST /api/assistant/message  {"text", "session_id"}   LLM assistant (N01)
  POST /api/assistant/tts  {"text"}                 MP3 reply (N02)
  GET  /api/ai/latest                               gateway AI result (T09)
  + dashboard data routes (dashboard_api.py): telemetry, stream, event log, chat history

Run:  cd ai/HEAR && python api_server.py
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

from aiohttp import web

from config import MQTT_BROKER, MQTT_PORT  # loads .env first
from core.data_source import DataSource
from core.network_hint import NetworkHint
from assistant import Assistant, AssistantError
from core.logger import log_hear, log_mqtt
from core.mqtt_service import MQTTService
from dashboard_api import ActivityLogStore, setup_dashboard_routes
from domain.devices import DEVICE_TARGETS, normalize_device_target
from domain.devices.device_executor import DeviceExecutor
from services.ai_result_publisher import AiResultPublisher
from tts import synthesize_speech_mp3
from telemetry.freshness import current_ai

SENSOR_WRITES = {"temperature", "humidity", "light"}


def jsonable(value: Any) -> Any:
	return json.loads(json.dumps(value, default=str, ensure_ascii=False))


async def read_json(request: web.Request) -> dict | None:
	try:
		body = await request.json()
	except (json.JSONDecodeError, UnicodeDecodeError):
		return None
	return body if isinstance(body, dict) else None


@web.middleware
async def cors_middleware(request: web.Request, handler):
	response = web.Response(status=204) if request.method == "OPTIONS" else await handler(request)
	if response.prepared:  # streaming responses (SSE) set their own headers
		return response
	response.headers.setdefault("Access-Control-Allow-Origin", "*")
	response.headers["Access-Control-Allow-Methods"] = "GET,POST,PUT,OPTIONS"
	response.headers["Access-Control-Allow-Headers"] = "Content-Type,Cache-Control,Pragma"
	# Chrome asks this before a page on the board's network (192.168.4.1) may call localhost
	response.headers["Access-Control-Allow-Private-Network"] = "true"
	return response


PORTAL_ORIGIN = "http://192.168.4.1"


async def handle_network_hint(request: web.Request) -> web.Response:
	"""Pre-fill for the board config portal. Carries the device token, so only the portal may read it."""
	if request.headers.get("Origin") != PORTAL_ORIGIN:
		return web.json_response({"ok": False, "error": "portal_only"}, status=403)
	response = web.json_response(request.app["network_hint"].hint(MQTT_PORT))
	response.headers["Access-Control-Allow-Origin"] = PORTAL_ORIGIN
	response.headers["Vary"] = "Origin"
	return response


def runtime_state(app: web.Application) -> dict[str, Any]:
	mqtt = app["mqtt"]
	snapshot = mqtt.get_sensor_snapshot()
	return {
		"ok": True,
		"mode": mqtt.mode,
		"data_source": app["data_source"].status() if app.get("data_source") else {"mode": mqtt.mode},
		"mqtt": {
			"broker": MQTT_BROKER,
			"port": MQTT_PORT,
			"connected": bool(getattr(mqtt.client, "is_connected", lambda: False)()),
		},
		"last_seen_at": snapshot.get("last_seen_at"),
		"freshness": snapshot.get("freshness", {}),
		"historical": snapshot.get("historical"),
		"runtime": snapshot.get("runtime", {}),
		"devices": app["devices"].get_device_status_report(),
		"sensors": mqtt.get_sensor_readings_snapshot(),
		"network": mqtt.get_network_snapshot(),
		"ai": current_ai(app["ai_publisher"].detector.latest(), snapshot["freshness"]),
	}


async def handle_runtime_status(request: web.Request) -> web.Response:
	return web.json_response(jsonable(runtime_state(request.app)))


async def handle_ai_latest(request: web.Request) -> web.Response:
	snapshot = request.app["mqtt"].get_sensor_snapshot()
	return web.json_response(jsonable(current_ai(request.app["ai_publisher"].detector.latest(), snapshot["freshness"])))


async def handle_set_device_state(request: web.Request) -> web.Response:
	target = normalize_device_target(request.match_info.get("target"))
	if target is None:
		return web.json_response(
			{"ok": False, "error": "invalid_device_target", "valid_targets": sorted(DEVICE_TARGETS)},
			status=400,
		)
	body = await read_json(request)
	if body is None or not isinstance(body.get("state"), bool):
		return web.json_response({"ok": False, "error": "state must be boolean"}, status=400)
	result = await asyncio.to_thread(request.app["devices"].control_device_state, target, body["state"])
	return web.json_response(jsonable(result), status=200 if result.get("ok") else 409)


async def handle_rpc(request: web.Request) -> web.Response:
	body = await read_json(request)
	if not body or not body.get("method") or "params" not in body:
		return web.json_response({"ok": False, "error": "method and params are required"}, status=400)
	result = await asyncio.to_thread(request.app["mqtt"].publish_rpc, body["method"], body["params"])
	return web.json_response(jsonable(result), status=200 if result.get("ok") else 409)


async def handle_sensor_write(request: web.Request) -> web.Response:
	sensor = str(request.match_info.get("sensor") or "").lower()
	if sensor not in SENSOR_WRITES:
		return web.json_response({"ok": False, "error": "invalid_sensor", "valid_sensors": sorted(SENSOR_WRITES)}, status=400)
	if request.app["mqtt"].mode != "sim":
		return web.json_response({"ok": False, "error": "sensor_write_simulator_only"}, status=409)
	body = await read_json(request)
	value = (body or {}).get("value")
	if isinstance(value, bool) or not isinstance(value, int | float):
		return web.json_response({"ok": False, "error": "value must be numeric"}, status=400)
	mqtt = request.app["mqtt"]
	if request.app.get("data_source"):
		request.app["data_source"].set_override(sensor, float(value))  # built-in simulator
	result = await asyncio.to_thread(mqtt.publish_rpc, "setSensorValue", {"sensor": sensor, "value": value})
	if not result.get("ok") and request.app.get("data_source") and time.time() - mqtt.last_local_ingest >= 15:
		result = {"ok": True, "reason": "simulator_override", "sensor": sensor, "value": value}
	return web.json_response(jsonable(result), status=200 if result.get("ok") else 409)


def _activity_results(tool_results: list[dict]) -> list[dict]:
	"""Shape set_device results the way the dashboard's activity log expects."""
	out = []
	for r in tool_results:
		if r["name"] != "set_device" or r["result"].get("error"):
			continue
		on = r["result"]["requested_state"] == "on"
		for d in r["result"]["devices"]:
			out.append({
				"capability_name": "turn_on_device" if on else "turn_off_device",
				"ok": d.get("ok"),
				"status": d.get("reason"),
				"changed_entities": [d.get("target") or d["device"]],
				"raw_metadata": {"target": d.get("target")},
			})
	return out


async def handle_assistant_message(request: web.Request) -> web.Response:
	body = await read_json(request)
	text = str((body or {}).get("text") or "").strip()
	if not text:
		return web.json_response({"ok": False, "error": "text is required"}, status=400)
	session_id = str(body.get("session_id") or body.get("user_id") or "dashboard")
	try:
		result = await request.app["assistant"].handle(text, session_id=session_id)
	except AssistantError as exc:
		return web.json_response({"ok": False, "error": "assistant_error", "message": str(exc)}, status=502)
	except Exception as exc:  # network errors, timeouts
		return web.json_response({"ok": False, "error": "assistant_error", "message": f"{type(exc).__name__}: {exc}"}, status=502)
	result["agent_name"] = "hear_assistant"
	result["metadata"] = {"model": result["model"], "latency_ms": result["latency_ms"],
						  "tool_execution_results": _activity_results(result["tool_results"])}
	return web.json_response(jsonable(result))


async def handle_assistant_tts(request: web.Request) -> web.Response:
	body = await read_json(request)
	text = str((body or {}).get("text") or "").strip()
	if not text:
		return web.json_response({"ok": False, "error": "text is required"}, status=400)
	lang = str(body.get("lang") or "vi").strip().lower() or "vi"
	try:
		audio = await asyncio.to_thread(synthesize_speech_mp3, text, lang=lang)
	except ValueError as exc:
		return web.json_response({"ok": False, "error": str(exc)}, status=400)
	except RuntimeError as exc:
		return web.json_response({"ok": False, "error": str(exc)}, status=503)
	except Exception as exc:
		return web.json_response({"ok": False, "error": f"tts_failed: {exc}"}, status=502)
	return web.Response(body=audio, content_type="audio/mpeg",
						headers={"Cache-Control": "no-store", "Content-Disposition": 'inline; filename="hear-reply.mp3"'})


async def start_background(app: web.Application) -> None:
	app["ai_publisher_task"] = asyncio.create_task(app["ai_publisher"].run())


async def cleanup(app: web.Application) -> None:
	task = app.get("ai_publisher_task")
	if task is not None:
		task.cancel()
	app["data_source"].stop()
	app["network_hint"].stop()
	app["mqtt"].disconnect()


def create_app() -> web.Application:
	logging.basicConfig(level=logging.INFO, format="%(message)s")
	mqtt = MQTTService(broker_address=MQTT_BROKER, port=MQTT_PORT)
	# The broker may still be starting (e.g. all terminals launched together): retry for 30 s
	deadline = time.monotonic() + 30
	while True:
		try:
			mqtt.connect_client_only()
			break
		except (ConnectionRefusedError, OSError) as exc:
			if time.monotonic() >= deadline:
				raise RuntimeError(f"Cannot connect to the MQTT broker {MQTT_BROKER}:{MQTT_PORT} ({exc})") from exc
			log_mqtt(f"Waiting for the MQTT broker {MQTT_BROKER}:{MQTT_PORT} ...")
			time.sleep(2)
	log_mqtt(f"Connected {MQTT_BROKER}:{MQTT_PORT}")

	app = web.Application(middlewares=[cors_middleware])
	app["mqtt"] = mqtt
	app["data_source"] = mqtt.data_source = DataSource(mqtt)
	app["data_source"].start()
	app["network_hint"] = NetworkHint()
	app["network_hint"].start()
	log_hear(f"Data source: MODE={app['data_source'].setting}")
	app["devices"] = DeviceExecutor(mqtt)
	app["activity_logs"] = ActivityLogStore()
	app["ai_publisher"] = AiResultPublisher(mqtt, activity_logs=app["activity_logs"])
	app["assistant"] = Assistant(mqtt, app["devices"], ai_latest=app["ai_publisher"].detector.latest)
	log_hear(f"Assistant model: {app['assistant'].model} (fallback {app['assistant'].fallback_model})")

	app.router.add_get("/api/runtime/status", handle_runtime_status)
	app.router.add_get("/api/devices/status", handle_runtime_status)
	app.router.add_get("/api/network/hint", handle_network_hint)
	app.router.add_get("/api/ai/latest", handle_ai_latest)
	app.router.add_post("/api/devices/{target}/state", handle_set_device_state)
	app.router.add_post("/api/rpc", handle_rpc)
	app.router.add_post("/api/sensors/{sensor}/value", handle_sensor_write)
	app.router.add_post("/api/assistant/message", handle_assistant_message)
	app.router.add_post("/api/assistant/tts", handle_assistant_tts)
	setup_dashboard_routes(app)
	app.router.add_options("/{tail:.*}", lambda request: web.Response(status=204))
	app.on_startup.append(start_background)
	app.on_cleanup.append(cleanup)
	return app


if __name__ == "__main__":
	web.run_app(create_app(), host="0.0.0.0", port=3002)
