"""Dashboard data API served by the HEAR API (T10, N06), without a database.

The web dashboard is a read-mostly companion to the CoreIOT dashboard: it shows
live data, charts, AI results and an event log. Everything lives in RAM and is
cleared when the API restarts.

Routes (same paths the dashboard used with the old Node + MongoDB backend):
  GET  /api/telemetry                       chart points from TelemetryHistory
  GET  /api/sensors/latest                  newest point
  GET  /api/sensors/stream                  Server-Sent Events, event "telemetry"
  GET  /api/activity-logs                   event log (filters, paging)
  POST /api/activity-logs                   add an event
  GET  /api/interaction-sessions/{chat_id}  chat history of the session
  POST /api/interaction-sessions/messages   append chat messages
"""

from __future__ import annotations

import asyncio
import itertools
import json
import threading
import time
from collections import deque
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from aiohttp import web

VN_TZ = timezone(timedelta(hours=7))
CHART_BUCKET_SECONDS = 5
MAX_ACTIVITY_LOGS = 2000
MAX_CHAT_MESSAGES = 200
SEVERITY_PRIORITY = {"danger": 4, "warning": 3, "success": 2, "info": 1, "neutral": 0}
DEFAULT_DEVICE_ID = "device_0001"


def _iso(dt: datetime) -> str:
	return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _vn_time(dt: datetime) -> str:
	return dt.astimezone(VN_TZ).strftime("%H:%M:%S")


def _vn_datetime(dt: datetime) -> str:
	return dt.astimezone(VN_TZ).strftime("%d/%m/%Y %H:%M:%S")


def _parse_time(value: str | None) -> datetime | None:
	"""Accept epoch milliseconds or an ISO date."""
	if value in (None, ""):
		return None
	try:
		number = float(value)
		return datetime.fromtimestamp(number / 1000, tz=UTC)
	except ValueError:
		pass
	try:
		parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
	except ValueError:
		return None
	return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _int(value: Any, default: int, lo: int, hi: int) -> int:
	try:
		number = int(value)
	except (TypeError, ValueError):
		return default
	return max(lo, min(hi, number))


def point_to_payload(point: dict[str, Any]) -> dict[str, Any]:
	"""TelemetryHistory point -> the JSON shape the dashboard charts expect."""
	recorded_at: datetime = point["recorded_at"]
	ts = int(recorded_at.timestamp())
	bucket = datetime.fromtimestamp(ts - ts % CHART_BUCKET_SECONDS, tz=UTC)
	runtime = point.get("runtime") or {}
	return {
		"id": point.get("seq"),
		"timestamp": int(recorded_at.timestamp() * 1000),
		"recorded_at": _iso(recorded_at),
		"time": _vn_time(recorded_at),
		"chart_timestamp": int(bucket.timestamp() * 1000),
		"chart_recorded_at": _iso(bucket),
		"chart_time": _vn_time(bucket),
		"sensors": point.get("sensors") or {},
		"devices": point.get("devices") or {},
		"network": point.get("network") or {},
		"runtime": runtime,
		"ai": point.get("ai") or {},
		"last_seen_at": _iso(recorded_at),
		"metadata": {"device_id": DEFAULT_DEVICE_ID, "mode": runtime.get("mode")},
	}


class ActivityLogStore:
	"""Event log in RAM (N06): device control, assistant actions, AI events."""

	def __init__(self, max_items: int = MAX_ACTIVITY_LOGS) -> None:
		self._items: deque[dict[str, Any]] = deque(maxlen=max_items)
		self._lock = threading.Lock()
		self._counter = itertools.count(1)

	def add(self, payload: dict[str, Any]) -> dict[str, Any]:
		now = datetime.now(UTC)
		severity = str(payload.get("severity") or payload.get("status") or "info").lower()
		if severity == "alert":
			severity = "danger"
		message = payload.get("message") or payload.get("response_text") or ""
		log_id = f"log_{int(time.time() * 1000)}_{next(self._counter)}"
		doc = {
			"id": log_id,
			"log_id": log_id,
			"user_id": payload.get("user_id") or "system",
			"user_name": payload.get("user_name") or "",
			"env_id": payload.get("env_id") or "env_0001",
			"device_id": payload.get("device_id") or DEFAULT_DEVICE_ID,
			"target_id": payload.get("target_id") or "",
			"device_name": payload.get("device_name") or "",
			"room": payload.get("room") or "",
			"event_type": payload.get("event_type") or "system",
			"trigger_source": payload.get("trigger_source") or "system",
			"severity": severity,
			"status": severity,
			"priority": SEVERITY_PRIORITY.get(severity, 0),
			"action": payload.get("action") or "",
			"message": message,
			"response_text": message,
			"actor_type": payload.get("actor_type") or "",
			"actor_name": payload.get("actor_name") or payload.get("user_name") or "",
			"old_value": payload.get("old_value"),
			"new_value": payload.get("new_value"),
			"details": payload.get("details") or {},
			"metadata": payload.get("metadata") or {},
			"show_on_sidebar": payload.get("show_on_sidebar", True) is not False,
			"created_at": _iso(now),
			"createdAt": _iso(now),
			"created_at_vn": _vn_datetime(now),
			"timestamp": int(now.timestamp() * 1000),
		}
		with self._lock:
			self._items.append(doc)
		return dict(doc)

	def query(self, q: dict[str, str]) -> dict[str, Any]:
		surface = (q.get("surface") or "audit").lower()
		page = _int(q.get("page"), 1, 1, 10_000)
		page_size = _int(q.get("page_size") or q.get("pageSize") or q.get("limit"), 15, 1, 100)
		exclude = {x for x in (q.get("exclude_ids") or "").split(",") if x}
		since = _parse_time(q.get("from"))
		until = _parse_time(q.get("to"))
		search = (q.get("search") or "").strip().lower()
		exact = {
			field: q.get(field) or q.get(alias)
			for field, alias in (
				("event_type", "eventType"),
				("severity", "severity"),
				("trigger_source", "triggerSource"),
				("room", "room"),
				("target_id", "targetId"),
				("device_id", "deviceId"),
			)
		}

		def keep(doc: dict[str, Any]) -> bool:
			if surface == "sidebar" and not doc["show_on_sidebar"]:
				return False
			if doc["log_id"] in exclude:
				return False
			for field, value in exact.items():
				if value and value != "all" and str(doc.get(field, "")).lower() != value.lower():
					return False
			created = _parse_time(doc["created_at"])
			if since and created < since:
				return False
			if until and created > until:
				return False
			if search:
				haystack = " ".join(
					str(doc.get(k, "")) for k in ("message", "device_name", "actor_name")
				).lower()
				if search not in haystack:
					return False
			return True

		with self._lock:
			matches = [dict(doc) for doc in reversed(self._items) if keep(doc)]
		start = 0 if surface == "sidebar" else (page - 1) * page_size
		return {
			"items": matches[start : start + page_size],
			"total": len(matches),
			"page": page,
			"pageSize": page_size,
		}


class ChatHistoryStore:
	"""Assistant chat history per chat id, in RAM."""

	def __init__(self) -> None:
		self._sessions: dict[str, dict[str, Any]] = {}
		self._lock = threading.Lock()
		self._counter = itertools.count(1)

	def get(self, chat_id: str) -> dict[str, Any]:
		with self._lock:
			session = self._sessions.get(chat_id)
			if session is None:
				return {"session": None, "messages": []}
			return {
				"session": {k: v for k, v in session.items() if k != "messages"},
				"messages": list(session["messages"]),
			}

	def append(self, payload: dict[str, Any]) -> dict[str, Any]:
		chat_id = str(payload.get("chat_id") or "dashboard")
		now = datetime.now(UTC)
		with self._lock:
			session = self._sessions.setdefault(
				chat_id,
				{
					"chat_id": chat_id,
					"user_id": payload.get("user_id") or "dashboard",
					"model_name": payload.get("model_name") or "HEAR Assistant",
					"created_at": _iso(now),
					"messages": deque(maxlen=MAX_CHAT_MESSAGES),
				},
			)
			session["updated_at"] = _iso(now)
			added = []
			for message in payload.get("messages") or []:
				if not isinstance(message, dict) or not message.get("text"):
					continue
				created = _parse_time(message.get("created_at")) or now
				doc = {
					"message_id": f"msg_{next(self._counter)}",
					"role": message.get("role") if message.get("role") in {"assistant", "system"} else "user",
					"text": str(message["text"]),
					"created_at": _iso(created),
					"created_at_vn": _vn_datetime(created),
					"timestamp": int(created.timestamp() * 1000),
					"metadata": message.get("metadata") or {},
				}
				session["messages"].append(doc)
				added.append(doc)
		return {"ok": True, "chat_id": chat_id, "messages": added}


# ---------------------------------------------------------------- handlers


async def _json_body(request: web.Request) -> dict[str, Any] | None:
	try:
		body = await request.json()
	except (json.JSONDecodeError, UnicodeDecodeError):
		return None
	return body if isinstance(body, dict) else None


async def handle_telemetry(request: web.Request) -> web.Response:
	q = request.rel_url.query
	since, until = _parse_time(q.get("from")), _parse_time(q.get("to"))
	default_limit = 10_000 if (since or until) else 300
	limit = _int(q.get("limit"), default_limit, 1, 20_000)
	points = request.app["mqtt"].history.window(since=since, until=until, limit=limit)
	return web.json_response([point_to_payload(p) for p in points])


def current_point_payload(mqtt, point):
	"""Historical charts stay raw; current/SSE values carry bounded freshness."""
	payload = point_to_payload(point)
	snapshot = mqtt.get_sensor_snapshot()
	payload["freshness"] = snapshot["freshness"]
	fw_version = (getattr(mqtt, "latest_metadata", {}) or {}).get("values", {}).get("current_fw_version")
	if fw_version:
		payload["metadata"]["fw_version"] = fw_version
	if not snapshot["freshness"]["data_fresh"]:
		payload["historical"] = {key: payload.get(key) for key in ("sensors", "devices", "network", "ai")}
		for key in ("sensors", "devices", "network"):
			payload[key] = snapshot.get(key, {})
		payload["ai"] = {"status": "unknown", "event": "stale_data", "score": None}
	else:
		payload["devices"] = snapshot.get("devices", {})
	return payload


async def handle_sensors_latest(request: web.Request) -> web.Response:
	point = request.app["mqtt"].history.latest()
	if point is None:
		return web.json_response({"error": "No sensor data yet"}, status=404)
	return web.json_response(current_point_payload(request.app["mqtt"], point))


async def handle_sensors_stream(request: web.Request) -> web.StreamResponse:
	response = web.StreamResponse(
		headers={
			"Content-Type": "text/event-stream",
			"Cache-Control": "no-cache",
			"Connection": "keep-alive",
			"Access-Control-Allow-Origin": "*",
		}
	)
	await response.prepare(request)
	history = request.app["mqtt"].history
	last_seq = None
	last_signature = None
	try:
		while True:
			point = history.latest()
			payload = current_point_payload(request.app["mqtt"], point) if point is not None else None
			signature = json.dumps({"fresh": payload["freshness"]["data_fresh"], "devices": payload.get("devices", {})}, sort_keys=True) if payload else None
			if point is not None and (point.get("seq") != last_seq or signature != last_signature):
				last_seq = point.get("seq")
				last_signature = signature
				data = json.dumps(payload, ensure_ascii=False)
				await response.write(f"event: telemetry\ndata: {data}\n\n".encode())
			else:
				await response.write(b": keep-alive\n\n")
			await asyncio.sleep(1)
	except (ConnectionResetError, asyncio.CancelledError):
		pass
	return response


async def handle_activity_logs_get(request: web.Request) -> web.Response:
	return web.json_response(request.app["activity_logs"].query(dict(request.rel_url.query)))


async def handle_activity_logs_post(request: web.Request) -> web.Response:
	body = await _json_body(request)
	if body is None:
		return web.json_response({"error": "invalid_json"}, status=400)
	if not (body.get("message") or body.get("response_text")):
		return web.json_response({"error": "message is required"}, status=400)
	log = request.app["activity_logs"].add(body)
	return web.json_response({"success": True, "log": log}, status=201)


async def handle_chat_get(request: web.Request) -> web.Response:
	return web.json_response(request.app["chat_history"].get(request.match_info["chat_id"]))


async def handle_chat_post(request: web.Request) -> web.Response:
	body = await _json_body(request)
	if body is None:
		return web.json_response({"error": "invalid_json"}, status=400)
	return web.json_response(request.app["chat_history"].append(body), status=201)


def setup_dashboard_routes(app: web.Application) -> None:
	app.setdefault("activity_logs", ActivityLogStore())
	app.setdefault("chat_history", ChatHistoryStore())
	app.router.add_get("/api/telemetry", handle_telemetry)
	app.router.add_get("/api/sensors/latest", handle_sensors_latest)
	app.router.add_get("/api/sensors/stream", handle_sensors_stream)
	app.router.add_get("/api/activity-logs", handle_activity_logs_get)
	app.router.add_post("/api/activity-logs", handle_activity_logs_post)
	app.router.add_get("/api/interaction-sessions/{chat_id}", handle_chat_get)
	app.router.add_post("/api/interaction-sessions/messages", handle_chat_post)
