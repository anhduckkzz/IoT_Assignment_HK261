"""Tests for the HEAR gateway code (no broker, no network, no real LLM).

Run from ai/HERA:  python tests/test_hear.py      (or: python -m pytest tests)
"""

from __future__ import annotations

import asyncio
import json
import random
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from assistant import Assistant, AssistantError  # noqa: E402
from domain.devices.device_executor import DeviceExecutor  # noqa: E402
from services.event_detector import EventDetector  # noqa: E402
from telemetry.history import TelemetryHistory  # noqa: E402


class FakeMQTT:
	"""Stands in for MQTTManager: records RPCs, reports device states."""

	def __init__(self) -> None:
		self.published: list[tuple[str, object]] = []
		self.history = TelemetryHistory(max_points=100)
		self.sensor_state = {
			"sensors": {"dht20": {"temperature": 29.5, "humidity": 62.0}, "light": {"value": 55.0}},
			"devices": {"mini_fan": {"status": False}, "relay": {"status": False}, "neo_led": {"status": True}},
			"last_seen_at": datetime.now(UTC).isoformat(),
		}

	def publish_rpc(self, method, params):
		self.published.append((method, params))
		return {"ok": True, "reason": "acknowledged", "response": params, "confirmation": "firmware_ack"}

	def get_device_snapshot(self):
		return dict(self.sensor_state["devices"])

	def get_sensor_snapshot(self):
		return dict(self.sensor_state)

	def get_sensor_readings_snapshot(self):
		return dict(self.sensor_state["sensors"])


def tool_call(name, args, call_id="c1"):
	return {"choices": [{"message": {"content": "", "tool_calls": [
		{"id": call_id, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}}]}


def text_reply(text):
	return {"choices": [{"message": {"content": text}}]}


class ScriptedLLM:
	"""Returns prepared responses in order and records the requests."""

	def __init__(self, *responses):
		self.responses = list(responses)
		self.requests = []

	async def __call__(self, body):
		self.requests.append(body)
		item = self.responses.pop(0)
		if isinstance(item, Exception):
			raise item
		return item


def test_device_executor_sends_set_state_rpc():
	mqtt = FakeMQTT()
	ex = DeviceExecutor(mqtt)
	assert ex.control_device_state("mini_fan", True)["ok"]
	assert ex.control_device_state("relay", True)["ok"]
	assert mqtt.published == [("setStateFAN", True), ("setStateRELAY", True)]
	# cached on must still send a fresh command
	assert ex.control_device_state("neo_led", True)["reason"] == "acknowledged"
	assert not ex.control_device_state("main_led", True)["ok"]


def test_assistant_turns_on_fan_through_tool_call():
	mqtt = FakeMQTT()
	llm = ScriptedLLM(tool_call("set_device", {"devices": ["fan"], "on": True}), text_reply("Đã bật quạt."))
	bot = Assistant(mqtt, DeviceExecutor(mqtt), http_post=llm)
	result = asyncio.run(bot.handle("bật quạt giúp mình", session_id="t1"))
	assert mqtt.published == [("setStateFAN", True)], mqtt.published
	assert result["text"] == "Đã bật quạt." and result["tools_used"] == ["set_device"]
	assert llm.requests[0]["model"].endswith(":free")
	# second request carries the tool result back to the model
	assert llm.requests[1]["messages"][-1]["role"] == "tool"


def test_assistant_multiple_devices_and_status():
	mqtt = FakeMQTT()
	llm = ScriptedLLM(
		tool_call("set_device", {"devices": ["rgb", "relay"], "on": False}), text_reply("Đã tắt đèn và TV."),
		tool_call("get_status", {}), text_reply("Nhiệt độ 29,5 độ."),
	)
	bot = Assistant(mqtt, DeviceExecutor(mqtt), http_post=llm)
	asyncio.run(bot.handle("tắt đèn với tivi", session_id="t2"))
	assert mqtt.published == [("setStateRGB", False), ("setStateRELAY", False)], mqtt.published  # cache cannot replace ACK
	result = asyncio.run(bot.handle("nhiệt độ bao nhiêu", session_id="t2"))
	status = json.loads(llm.requests[3]["messages"][-1]["content"])
	assert status["temperature_c"] == 29.5 and status["devices"]["fan"] is False
	assert result["text"] == "Nhiệt độ 29,5 độ."
	# memory: the second question is sent with the first exchange
	assert any(m.get("content") == "tắt đèn với tivi" for m in llm.requests[2]["messages"])


def test_assistant_falls_back_to_second_free_model():
	mqtt = FakeMQTT()
	llm = ScriptedLLM(AssistantError("429 rate limited"), text_reply("Xin chào!"))
	bot = Assistant(mqtt, DeviceExecutor(mqtt), http_post=llm)
	result = asyncio.run(bot.handle("chào", session_id="t3"))
	assert result["text"] == "Xin chào!"
	assert result["model"] == bot.fallback_model != bot.model


def test_history_tool_summarises_ram_history():
	mqtt = FakeMQTT()
	now = datetime.now(UTC)
	for i, t in enumerate([28.0, 30.0, 32.0]):
		mqtt.history.append({"sensors": {"dht20": {"temperature": t, "humidity": 60.0}, "light": {"value": 50.0}}},
							recorded_at=now - timedelta(seconds=30 - i * 10))
	out = Assistant(mqtt, DeviceExecutor(mqtt), http_post=ScriptedLLM()).run_tool("get_history", {"minutes": 5})
	assert out["samples"] == 3 and out["temperature_c"] == {"min": 28.0, "max": 32.0, "avg": 30.0, "last": 32.0}


def test_event_detector_rules_and_trained_model():
	start = datetime(2026, 12, 4, 3, 0, tzinfo=UTC)  # 10:00 local time
	rng = random.Random(1)

	def noisy(**override):
		sample = {"temperature": 29.0 + rng.gauss(0, 0.12), "humidity": 65.0 + rng.gauss(0, 0.6),
				  "light": 70.0 + rng.gauss(0, 1.5)}
		sample.update(override)
		return sample

	def run(detector, samples, offset=0):
		result = None
		for i, sensors in enumerate(samples):
			result = detector.update({"sensors": sensors}, when=start + timedelta(seconds=5 * (offset + i)))
		return result

	detector = EventDetector()
	assert detector.model is not None, "trained model missing: run ai/ml/train_anomaly_model.py"
	assert run(detector, [noisy() for _ in range(120)])["status"] == "normal"
	hot = run(EventDetector(model=None), [noisy(temperature=37.5)])
	assert hot["event"] == "high_temperature", hot
	stuck = run(detector, [{"temperature": 29.0, "humidity": 65.0, "light": noisy()["light"]} for _ in range(30)], 120)
	assert stuck["event"] == "ml_anomaly", stuck
	dark = run(EventDetector(), [noisy() for _ in range(120)] + [noisy(light=0.3) for _ in range(6)])
	assert dark["event"] == "ml_anomaly", dark


if __name__ == "__main__":
	tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
	for test in tests:
		test()
		print("ok  ", test.__name__)
	print(f"{len(tests)} tests passed")
