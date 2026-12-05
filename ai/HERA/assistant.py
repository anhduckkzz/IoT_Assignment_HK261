"""HEAR virtual assistant (N01): one LLM, three tools, no agent framework.

The user's message goes to a single OpenRouter model (free tier) together with
three tools. The model either answers directly or calls tools; tool results are
sent back and the model writes the final reply. At most MAX_TOOL_ROUNDS rounds.

Tools
  set_device(devices, on)   turn fan / relay / rgb on or off (firmware RPC
                            setStateFAN / setStateRELAY / setStateRGB)
  get_status()              current temperature, humidity, light, device states,
                            gateway AI result (T09) and on-board TinyML result
  get_history(minutes)      min / max / average of the sensors over the last minutes

Models (free, both support tool calling; tested with Vietnamese commands):
  OPENROUTER_MODEL           default nvidia/nemotron-3.5-super-vl:free
  OPENROUTER_FALLBACK_MODEL  default nvidia/nemotron-3.5-lightning:free, used when
                             the main model is rate-limited or fails
Conversation memory: last MEMORY_TURNS exchanges per session, in RAM.
"""

from __future__ import annotations

import json
import os
import re
import threading
import unicodedata
import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from statistics import fmean
from telemetry.freshness import assess, null_values, current_ai
from typing import Any

import aiohttp
import asyncio

OPENROUTER_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/") + "/chat/completions"
DEFAULT_MODEL = "nvidia/nemotron-3.5-super-vl:free"
DEFAULT_FALLBACK_MODEL = "nvidia/nemotron-3.5-lightning:free"
MAX_TOOL_ROUNDS = 3
MEMORY_TURNS = 6
REQUEST_TIMEOUT_S = 45

# Messages that clearly need a tool (control or live data). If the model answers
# one of these without calling a tool, it is asked again with tool_choice=required.
NEEDS_TOOL = re.compile(
	r"\b(bat|tat|mo|dong|quat|den|tivi|tv|relay|nhiet|do am|anh sang|bat thuong|trang thai|"
	r"turn|switch|fan|light|temperature|humidity|status|anomal)\w*",
)


def _fold(text: str) -> str:
	text = text.replace("đ", "d").replace("Đ", "D").lower()
	return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")

# tool name -> HEAR device target (domain/devices/device_catalog.py)
DEVICE_TARGETS = {"fan": "mini_fan", "relay": "relay", "rgb": "neo_led"}
DEVICE_LABELS_VI = {"fan": "quạt", "relay": "relay (TV)", "rgb": "đèn RGB"}

SYSTEM_PROMPT = """Bạn là HEAR, trợ lý nhà thông minh của nhóm (board Yolo UNO, nền tảng CoreIOT).
Thiết bị điều khiển được (chỉ bật/tắt): fan = quạt, relay = TV/tivi/ổ cắm, rgb = đèn RGB (mọi "đèn").
Cảm biến: nhiệt độ và độ ẩm (DHT20), ánh sáng (% 0..100). Không có cảm biến gas.
AI trên gateway đánh giá dữ liệu: normal / warning / critical, kèm sự kiện và điểm bất thường.

Quy tắc:
- Mỗi yêu cầu bật/tắt đều PHẢI gọi set_device, kể cả khi trước đó đã làm; "tất cả", "hết" là cả 3 thiết bị.
- Mỗi câu hỏi về số đo, trạng thái thiết bị, bất thường hiện tại đều PHẢI gọi get_status (dữ liệu thay đổi liên tục, không dùng câu trả lời cũ).
- Câu hỏi về một khoảng thời gian thì gọi get_history; không nói số phút thì dùng 10 phút.
- Không bao giờ nói đã bật/tắt hay đưa ra số liệu nếu chưa có kết quả công cụ.
- data_fresh=false, giá trị null hoặc trạng thái unknown nghĩa là chưa có dữ liệu hiện tại; không suy diễn từ lịch sử hay bộ nhớ.
- Trả lời ngắn gọn bằng tiếng Việt, văn bản thường, không dùng markdown."""

TOOLS = [
	{
		"type": "function",
		"function": {
			"name": "set_device",
			"description": "Bật/tắt một hoặc nhiều thiết bị: fan (quạt), relay (TV/tivi), rgb (đèn). "
			"Chỉ đưa vào các thiết bị người dùng nhắc tới; 'tất cả' thì đưa cả 3.",
			"parameters": {
				"type": "object",
				"properties": {
					"devices": {
						"type": "array",
						"items": {"type": "string", "enum": list(DEVICE_TARGETS)},
						"description": "Các thiết bị cần đổi trạng thái",
					},
					"on": {"type": "boolean", "description": "true = bật, false = tắt"},
				},
				"required": ["devices", "on"],
			},
		},
	},
	{
		"type": "function",
		"function": {
			"name": "get_status",
			"description": "Đọc nhiệt độ, độ ẩm, ánh sáng, trạng thái quạt/relay/đèn và kết quả AI hiện tại.",
			"parameters": {"type": "object", "properties": {}},
		},
	},
	{
		"type": "function",
		"function": {
			"name": "get_history",
			"description": "Thống kê nhiệt độ, độ ẩm, ánh sáng (thấp nhất, cao nhất, trung bình) trong N phút gần đây.",
			"parameters": {
				"type": "object",
				"properties": {"minutes": {"type": "integer", "minimum": 1, "maximum": 1440}},
				"required": ["minutes"],
			},
		},
	},
]


class AssistantError(RuntimeError):
	pass


class Assistant:
	def __init__(self, mqtt, device_executor, ai_latest=None, http_post=None) -> None:
		self.mqtt = mqtt
		self.devices = device_executor
		self.ai_latest = ai_latest or (lambda: {})
		self.model = os.getenv("OPENROUTER_MODEL") or DEFAULT_MODEL
		self.fallback_model = os.getenv("OPENROUTER_FALLBACK_MODEL") or DEFAULT_FALLBACK_MODEL
		self._http_post = http_post or self._openrouter_post
		self._memory: dict[str, deque] = defaultdict(lambda: deque(maxlen=MEMORY_TURNS * 2))
		self._lock = threading.Lock()

	# ---------------------------------------------------------------- public
	async def handle(self, text: str, session_id: str = "dashboard") -> dict[str, Any]:
		t0 = time.perf_counter()
		with self._lock:
			history = list(self._memory[session_id])
		messages = [{"role": "system", "content": SYSTEM_PROMPT}, *history, {"role": "user", "content": text}]
		tool_results: list[dict] = []
		model_used = self.model
		reply = ""
		force_tools = False
		for _ in range(MAX_TOOL_ROUNDS + 2):
			message, model_used = await self._complete(messages, force_tools=force_tools)
			force_tools = False
			calls = message.get("tool_calls") or []
			if not calls and not tool_results and NEEDS_TOOL.search(_fold(text)):
				force_tools = True  # answered from memory instead of checking: ask again
				continue
			if not calls:
				reply = (message.get("content") or "").strip()
				break
			messages.append({"role": "assistant", "content": message.get("content") or "", "tool_calls": calls})
			for call in calls:
				name = call.get("function", {}).get("name", "")
				try:
					args = json.loads(call.get("function", {}).get("arguments") or "{}")
				except json.JSONDecodeError:
					args = {}
				result = await asyncio.to_thread(self.run_tool, name, args)
				tool_results.append({"name": name, "args": args, "result": result})
				messages.append({
					"role": "tool",
					"tool_call_id": call.get("id", name),
					"content": json.dumps(result, ensure_ascii=False, default=str),
				})
		if not reply or any(r["name"] == "set_device" and (r["result"].get("error") or any(not d.get("ok") for d in r["result"].get("devices", []))) for r in tool_results):
			reply = self._fallback_reply(tool_results)
		folded = _fold(text)
		explicit_current = re.search(r"\b(hien tai|bay gio|current|currently|right now)\b", folded)
		historical = re.search(r"\b(lich su|hom qua|truoc|qua khu|phut|gio qua|history|historical|yesterday|last|past|minutes)\b", folded)
		status_intent = re.search(r"\b(nhiet|do am|anh sang|trang thai|bat thuong|dang|temperature|humidity|status|light|anomal)\w*", folded)
		needs_current = bool(explicit_current or (status_intent and not historical))
		latest = self.mqtt.get_sensor_snapshot()
		latest_freshness = latest.get("freshness") or assess(latest.get("last_seen_at"),
			getattr(getattr(self.mqtt, "client", None), "is_connected", lambda: True)(), 15)
		current_sensors = latest.get("sensors") or {}
		requested_values = []
		for pattern, value in [
			(r"\b(nhiet|temperature)\w*", (current_sensors.get("dht20") or {}).get("temperature")),
			(r"\b(do am|humidity)\w*", (current_sensors.get("dht20") or {}).get("humidity")),
			(r"\b(anh sang|light)\w*", (current_sensors.get("light") or {}).get("value"))]:
			if re.search(pattern, folded):
				requested_values.append(value)
		missing_requested_current = needs_current and any(value is None for value in requested_values)
		stale_status_tool = any(r["name"] == "get_status" and not r["result"].get("data_fresh", False) for r in tool_results)
		status_tool_used = any(r["name"] == "get_status" for r in tool_results)
		if stale_status_tool or missing_requested_current or ((needs_current or status_tool_used) and not latest_freshness["data_fresh"]):
			reply = "Chưa có dữ liệu mới từ thiết bị; không thể xác nhận số đo hoặc trạng thái hiện tại. Dữ liệu cũ chỉ là lịch sử."
		with self._lock:
			self._memory[session_id].extend([{"role": "user", "content": text}, {"role": "assistant", "content": reply}])
		return {
			"ok": True,
			"text": reply,
			"model": model_used,
			"latency_ms": round((time.perf_counter() - t0) * 1000),
			"tools_used": [r["name"] for r in tool_results],
			"tool_results": tool_results,
		}

	# ----------------------------------------------------------------- tools
	def run_tool(self, name: str, args: dict) -> dict:
		if not isinstance(args, dict):
			return {"error": "tool_arguments_must_be_object"}
		if name == "set_device":
			devices = args.get("devices")
			if type(args.get("on")) is not bool or not isinstance(devices, list) or not devices or any(not isinstance(d, str) for d in devices):
				return {"error": "set_device_requires_device_list_and_boolean_on"}
			return self._set_device(devices, args["on"])
		if name == "get_status":
			return self._get_status()
		if name == "get_history":
			return self._get_history(args.get("minutes") or 10)
		return {"error": f"unknown tool {name}"}

	def _set_device(self, devices: list, on: bool) -> dict:
		done = []
		for device in dict.fromkeys(str(d).lower() for d in devices):
			target = DEVICE_TARGETS.get(device)
			if target is None:
				done.append({"device": device, "ok": False, "reason": "unknown_device"})
				continue
			result = self.devices.control_device_state(target, on)
			done.append({
				"device": device,
				"label": DEVICE_LABELS_VI[device],
				"target": target,
				"ok": bool(result.get("ok")),
				"reason": result.get("reason"),
				"confirmation": result.get("confirmation", "none"),
				"physical_confirmed": False,
				"request_ids": [c.get("request_id") for c in result.get("commands_sent", [])],
				"commands_sent": [c.get("method") for c in result.get("commands_sent", [])],
			})
		return {"requested_state": "on" if on else "off", "devices": done}

	def _get_status(self) -> dict:
		snapshot = self.mqtt.get_sensor_snapshot() or {}
		freshness = snapshot.get("freshness") or assess(snapshot.get("last_seen_at"),
			getattr(getattr(self.mqtt, "client", None), "is_connected", lambda: True)(), 15)
		sensors = snapshot.get("sensors") or {}
		dht = sensors.get("dht20") or {}
		light = sensors.get("light") or {}
		devices = self.devices.get_device_status_report()
		ai = current_ai(self.ai_latest() or {}, freshness)
		if not freshness["data_fresh"]:
			sensors = null_values(sensors)
			dht, light = sensors.get("dht20") or {}, sensors.get("light") or {}
			devices = {key: None for key in devices}
		last_seen = snapshot.get("last_seen_at")
		age = None
		if last_seen:
			try:
				age = round((datetime.now(UTC) - datetime.fromisoformat(last_seen)).total_seconds())
			except ValueError:
				age = None
		return {
			"temperature_c": dht.get("temperature"),
			"humidity_percent": dht.get("humidity"),
			"light_percent": light.get("value"),
			"data_age_seconds": freshness["data_age_seconds"],
			"data_fresh": freshness["data_fresh"],
			"freshness": freshness,
			"historical": snapshot.get("historical") if not freshness["data_fresh"] else None,
			"devices": {
				"fan": devices.get("mini_fan"),
				"relay": devices.get("relay"),
				"rgb": devices.get("neo_led"),
			},
			"ai": {
				"status": ai.get("status"),
				"event": ai.get("event"),
				"message": ai.get("message"),
				"score": ai.get("score"),
			},
			"tinyml_on_board": (sensors.get("tinyml") or {}).get("label"),
		}

	def _get_history(self, minutes: Any) -> dict:
		try:
			minutes = max(1, min(1440, int(minutes)))
		except (TypeError, ValueError):
			minutes = 10
		points = self.mqtt.history.window(since=datetime.now(UTC) - timedelta(minutes=minutes))
		out: dict[str, Any] = {"minutes": minutes, "samples": len(points)}
		for key, path in (("temperature_c", ("dht20", "temperature")), ("humidity_percent", ("dht20", "humidity")), ("light_percent", ("light", "value"))):
			values = []
			for p in points:
				v = (p.get("sensors") or {}).get(path[0]) or {}
				v = v.get(path[1]) if isinstance(v, dict) else None
				if isinstance(v, int | float):
					values.append(float(v))
			out[key] = (
				{"min": round(min(values), 1), "max": round(max(values), 1), "avg": round(fmean(values), 1), "last": round(values[-1], 1)}
				if values else None
			)
		return out

	# -------------------------------------------------------------- LLM call
	async def _complete(self, messages: list[dict], force_tools: bool = False) -> tuple[dict, str]:
		last_error = None
		for model in dict.fromkeys([self.model, self.fallback_model]):
			body = {
				"model": model,
				"messages": messages,
				"tools": TOOLS,
				"temperature": 0.2,
				"reasoning": {"enabled": False},
			}
			if force_tools:
				body["tool_choice"] = "required"
			try:
				data = await self._http_post(body)
			except AssistantError as exc:
				last_error = exc
				continue
			choices = data.get("choices") or []
			if choices:
				return choices[0].get("message") or {}, model
			last_error = AssistantError(str(data.get("error") or "empty response"))
		raise last_error or AssistantError("no model available")

	async def _openrouter_post(self, body: dict) -> dict:
		if not str(body.get("model", "")).endswith(":free"):
			raise AssistantError("Only explicitly free models are allowed for HEAR tests")
		key = (os.getenv("OPENROUTER_API_KEY") or "").strip()
		if not key or key.startswith("<"):
			raise AssistantError("OPENROUTER_API_KEY chưa được cấu hình trong .env")
		timeout = aiohttp.ClientTimeout(total=REQUEST_TIMEOUT_S)
		async with aiohttp.ClientSession(timeout=timeout) as session:
			async with session.post(
				OPENROUTER_URL,
				json=body,
				headers={"Authorization": f"Bearer {key}", "X-Title": "HEAR assistant"},
			) as response:
				data = await response.json(content_type=None)
				if response.status >= 400 or "error" in data:
					raise AssistantError(f"{body['model']}: HTTP {response.status} {str(data.get('error'))[:160]}")
				return data

	@staticmethod
	def _fallback_reply(tool_results: list[dict]) -> str:
		for r in reversed(tool_results):
			if r["name"] == "set_device":
				if r["result"].get("error"):
					return "Lệnh thiết bị không hợp lệ; chưa gửi lệnh điều khiển."
				names = ", ".join(d.get("label", d["device"]) for d in r["result"]["devices"] if d.get("ok"))
				state = "bật" if r["result"]["requested_state"] == "on" else "tắt"
				failed = [d.get("label", d["device"]) for d in r["result"]["devices"] if not d.get("ok")]
				return (f"Thiết bị đã phản hồi lệnh {state}: {names}. " if names else "") + ("Chưa xác nhận được: " + ", ".join(failed) + "." if failed else "")
		return "Mình đã xử lý yêu cầu."
