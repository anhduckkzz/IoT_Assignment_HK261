"""Gateway AI event detector (T09).

The board firmware no longer runs TinyML, so anomaly detection runs here on the
gateway. Every telemetry sample from the local broker is fed to
``EventDetector.update``; it keeps a rolling window per sensor and combines

* threshold rules  (gas >= GAS_THRESHOLD, temperature/humidity out of range,
  very low light), the same limits the CoreIOT alarms use, and
* a statistical check (z-score of the newest sample against the window), which
  catches sudden changes that are still inside the fixed limits,

into one result: status (normal / warning / critical), score 0..1, the event
code and a short message. ``AiResultPublisher`` sends it to the MQTT topic
``hera/ai/result``; the CoreIOT gateway turns it into ``ai_*`` telemetry.
"""

from __future__ import annotations

import math
import statistics
import threading
from collections import deque
from datetime import UTC, datetime
from typing import Any

from config import (
	AI_WINDOW_SIZE,
	AI_ZSCORE_ALERT,
	GAS_THRESHOLD,
	LIGHT_MIN_PERCENT,
	NORMAL_HUMI_MAX,
	NORMAL_HUMI_MIN,
	NORMAL_TEMP_MAX,
	NORMAL_TEMP_MIN,
)
from telemetry import sensor_value

SENSORS = ("temperature", "humidity", "gas", "light")
# Minimum spread used for the z-score so that a very flat window does not turn
# sensor noise into an "anomaly" (units: degC, %, ppm, %).
MIN_STDEV = {"temperature": 0.5, "humidity": 2.0, "gas": 25.0, "light": 5.0}
MIN_SAMPLES_FOR_STATS = 10

# Priority when several events fire at once (first wins).
EVENT_PRIORITY = (
	"gas_leak",
	"high_temperature",
	"low_temperature",
	"low_humidity",
	"high_humidity",
	"sudden_change",
	"low_light",
	"normal",
)

EVENT_MESSAGES_VI = {
	"gas_leak": "Nồng độ gas vượt ngưỡng, nguy cơ rò rỉ khí",
	"high_temperature": "Nhiệt độ cao hơn ngưỡng an toàn",
	"low_temperature": "Nhiệt độ thấp hơn bình thường",
	"low_humidity": "Độ ẩm quá thấp",
	"high_humidity": "Độ ẩm quá cao",
	"sudden_change": "Giá trị cảm biến thay đổi đột ngột so với bình thường",
	"low_light": "Phòng đang rất tối",
	"normal": "Mọi chỉ số trong ngưỡng bình thường",
	"no_data": "Chưa có dữ liệu cảm biến",
}


def _number(value: Any) -> float | None:
	if isinstance(value, bool) or value is None:
		return None
	try:
		number = float(value)
	except (TypeError, ValueError):
		return None
	return number if math.isfinite(number) else None


def _ratio_over(value: float, limit: float, span: float) -> float:
	"""0.6 at the limit, rising to 1.0 when value is `span` past the limit."""
	return min(1.0, 0.6 + 0.4 * max(0.0, value - limit) / span)


class EventDetector:
	"""Rolling-window anomaly / event detector for the four board sensors."""

	def __init__(self, window_size: int = AI_WINDOW_SIZE) -> None:
		self.window_size = max(window_size, MIN_SAMPLES_FOR_STATS)
		self._windows = {name: deque(maxlen=self.window_size) for name in SENSORS}
		self._lock = threading.Lock()
		self._latest: dict[str, Any] = self._empty_result()

	@staticmethod
	def _empty_result() -> dict[str, Any]:
		return {
			"status": "unknown",
			"score": 0.0,
			"event": "no_data",
			"message": EVENT_MESSAGES_VI["no_data"],
			"details": [],
			"readings": {},
			"ts": None,
		}

	def update(self, snapshot: dict) -> dict[str, Any]:
		"""Feed one normalized telemetry snapshot; return the new result."""
		readings = {name: _number(sensor_value(snapshot, name)) for name in SENSORS}
		with self._lock:
			zscores = self._zscores(readings)
			for name, value in readings.items():
				if value is not None:
					self._windows[name].append(value)
			result = self._evaluate(readings, zscores)
			self._latest = result
			return dict(result)

	def latest(self) -> dict[str, Any]:
		with self._lock:
			return dict(self._latest)

	def _zscores(self, readings: dict[str, float | None]) -> dict[str, float]:
		"""z-score of the new sample against the window before it."""
		scores: dict[str, float] = {}
		for name, value in readings.items():
			window = self._windows[name]
			if value is None or len(window) < MIN_SAMPLES_FOR_STATS:
				continue
			mean = statistics.fmean(window)
			stdev = max(statistics.pstdev(window), MIN_STDEV[name])
			scores[name] = (value - mean) / stdev
		return scores

	def _evaluate(
		self,
		readings: dict[str, float | None],
		zscores: dict[str, float],
	) -> dict[str, Any]:
		if all(value is None for value in readings.values()):
			return self._empty_result()

		temp = readings["temperature"]
		humi = readings["humidity"]
		gas = readings["gas"]
		light = readings["light"]
		events: dict[str, float] = {}
		details: list[str] = []

		if gas is not None and gas >= GAS_THRESHOLD:
			events["gas_leak"] = _ratio_over(gas, GAS_THRESHOLD, GAS_THRESHOLD * 0.5)
			details.append(f"Gas {gas:.0f} ppm >= {GAS_THRESHOLD:g} ppm")
		if temp is not None and temp > NORMAL_TEMP_MAX:
			events["high_temperature"] = _ratio_over(temp, NORMAL_TEMP_MAX, 10.0)
			details.append(f"Nhiệt độ {temp:.1f}°C > {NORMAL_TEMP_MAX:g}°C")
		elif temp is not None and temp < NORMAL_TEMP_MIN:
			events["low_temperature"] = 0.4
			details.append(f"Nhiệt độ {temp:.1f}°C < {NORMAL_TEMP_MIN:g}°C")
		if humi is not None and humi < NORMAL_HUMI_MIN:
			events["low_humidity"] = 0.5
			details.append(f"Độ ẩm {humi:.1f}% < {NORMAL_HUMI_MIN:g}%")
		elif humi is not None and humi > NORMAL_HUMI_MAX:
			events["high_humidity"] = 0.4
			details.append(f"Độ ẩm {humi:.1f}% > {NORMAL_HUMI_MAX:g}%")
		if light is not None and light < LIGHT_MIN_PERCENT:
			events["low_light"] = 0.2
			details.append(f"Ánh sáng {light:.0f}% < {LIGHT_MIN_PERCENT:g}%")

		if zscores:
			name, z = max(zscores.items(), key=lambda item: abs(item[1]))
			if abs(z) >= AI_ZSCORE_ALERT:
				events["sudden_change"] = min(0.9, 0.5 + 0.1 * (abs(z) - AI_ZSCORE_ALERT))
				details.append(f"{name} lệch {z:+.1f} độ lệch chuẩn so với {self.window_size} mẫu gần nhất")

		event = next(code for code in EVENT_PRIORITY if code in events or code == "normal")
		score = round(max(events.values(), default=0.0), 2)
		if score >= 0.8 or event == "gas_leak":
			status = "critical"
		elif score >= 0.4:
			status = "warning"
		else:
			status = "normal"

		return {
			"status": status,
			"score": score,
			"event": event,
			"message": EVENT_MESSAGES_VI[event],
			"details": details,
			"readings": {k: v for k, v in readings.items() if v is not None},
			"ts": datetime.now(UTC).isoformat(),
		}
