"""Gateway AI event detector (T09).

The board firmware runs no TinyML, so detection runs on the gateway (PC). Every
telemetry sample from the local broker is passed to ``EventDetector.update``.
The board has DHT20 (temperature, humidity) and a light sensor (% 0..100); the
gas sensor (MQ2) was removed from the project.

Two layers:

* Threshold rules, the same limits as the CoreIOT alarms: temperature above
  35 degC, humidity below 30 %, plus informational checks (cool, humid, dark).
* Trained model (services/ml_model.py: Isolation Forest + robust z-score, file
  models/anomaly_iforest.joblib, trained with ai/ml/train_anomaly_model.py). It
  catches what fixed thresholds miss: sudden jumps inside the limits, a stuck
  DHT20, light that does not fit the time of day, flickering light. If the model
  file or scikit-learn is missing, a simple z-score check on recent samples is
  used instead.

The result (status normal / warning / critical, score 0..1, event, message) is
published by AiResultPublisher to MQTT ``hear/ai/result``; the CoreIOT gateway
turns it into ``ai_*`` telemetry.
"""

from __future__ import annotations

import math
import os
import statistics
import threading
from collections import deque
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from config import (
	AI_ZSCORE_ALERT,
	LIGHT_MIN_PERCENT,
	NORMAL_HUMI_MAX,
	NORMAL_HUMI_MIN,
	NORMAL_TEMP_MAX,
	NORMAL_TEMP_MIN,
)
from core.logger import log_hera
from services.ml_features import FEATURE_WINDOW, LONG_WINDOW, SENSORS, feature_vector
from telemetry import sensor_value

# Fallback z-score (only when the trained model is unavailable)
MIN_STDEV = {"temperature": 0.5, "humidity": 2.0, "light": 5.0}
MIN_SAMPLES_FOR_STATS = 10

# Priority when several events fire at once (first wins).
EVENT_PRIORITY = (
	"high_temperature",
	"ml_anomaly",
	"low_humidity",
	"sudden_change",
	"high_humidity",
	"low_temperature",
	"low_light",
	"normal",
)

EVENT_MESSAGES_VI = {
	"high_temperature": "Nhiệt độ cao hơn ngưỡng an toàn",
	"ml_anomaly": "Mô hình AI phát hiện dữ liệu bất thường",
	"low_humidity": "Độ ẩm quá thấp",
	"sudden_change": "Giá trị cảm biến thay đổi đột ngột so với bình thường",
	"high_humidity": "Độ ẩm cao",
	"low_temperature": "Nhiệt độ thấp hơn bình thường",
	"low_light": "Phòng đang rất tối",
	"normal": "Mọi chỉ số trong ngưỡng bình thường",
	"no_data": "Chưa có dữ liệu cảm biến",
}

# Human explanation of the model's most deviating feature
FEATURE_HINTS_VI = {
	"temperature": "nhiệt độ bất thường",
	"humidity": "độ ẩm bất thường",
	"light": "ánh sáng không phù hợp với thời điểm trong ngày",
	"temperature_delta": "nhiệt độ thay đổi đột ngột",
	"humidity_delta": "độ ẩm thay đổi đột ngột",
	"light_delta": "ánh sáng thay đổi đột ngột",
	"temperature_std": "cảm biến nhiệt độ có thể bị treo hoặc nhiễu",
	"humidity_std": "cảm biến độ ẩm có thể bị treo hoặc nhiễu",
	"light_std": "ánh sáng nhấp nháy hoặc cảm biến ánh sáng bị treo",
	"temperature_long_delta": "nhiệt độ lệch xa so với một giờ qua",
	"humidity_long_delta": "độ ẩm lệch xa so với một giờ qua",
	"light_long_delta": "ánh sáng lệch xa so với một giờ qua",
	"hour_sin": "dữ liệu không phù hợp với giờ trong ngày",
	"hour_cos": "dữ liệu không phù hợp với giờ trong ngày",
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


def load_model():
	"""Load the trained model; None (with a log line) if it is not available."""
	from services import ml_model

	path = Path(os.getenv("AI_MODEL_PATH") or ml_model.DEFAULT_MODEL_PATH)
	if not path.exists():
		log_hera(f"AI model not found at {path}; using z-score fallback")
		return None
	try:
		model = ml_model.AnomalyModel.load(path)
	except Exception as exc:  # missing scikit-learn, version mismatch, ...
		log_hera(f"AI model could not be loaded ({exc}); using z-score fallback")
		return None
	log_hera(f"AI model loaded: {path.name} ({model.info()['train_samples']} training samples)")
	return model


class EventDetector:
	"""Threshold rules + trained anomaly model over a rolling window of samples."""

	def __init__(self, model: Any = "auto") -> None:
		self.model = load_model() if model == "auto" else model
		self._windows = {name: deque(maxlen=LONG_WINDOW + 1) for name in SENSORS}
		self._ml_streak = 0
		self._tinyml: dict | None = None
		self._lock = threading.Lock()
		self._latest: dict[str, Any] = self._empty_result()

	def _empty_result(self) -> dict[str, Any]:
		return {
			"status": "unknown",
			"score": 0.0,
			"event": "no_data",
			"message": EVENT_MESSAGES_VI["no_data"],
			"details": [],
			"readings": {},
			"ml": self._ml_info(None, False),
			"ts": None,
		}

	def _ml_info(self, scored: dict | None, flagged: bool) -> dict[str, Any]:
		if self.model is None:
			return {"available": False}
		info = {"available": True, "model": self.model.info(), "flagged": flagged}
		if scored:
			info.update(scored)
		else:
			info["warming_up"] = True
		return info

	def update(self, snapshot: dict, when: datetime | None = None) -> dict[str, Any]:
		"""Feed one normalized telemetry snapshot; return the new result."""
		when = when or datetime.now(UTC)
		readings = {name: _number(sensor_value(snapshot, name)) for name in SENSORS}
		# result of the on-board TinyML model (shown next to the gateway model)
		tinyml = (snapshot.get("sensors") or {}).get("tinyml") or {}
		self._tinyml = tinyml if tinyml.get("label") else None
		with self._lock:
			if self.model is None:
				zscores = self._fallback_zscores(readings)
			for name, value in readings.items():
				if value is not None:
					self._windows[name].append(value)
			scored = None
			if self.model is not None:
				vec = feature_vector(self._windows, when)
				if vec is not None:
					scored = self.model.score(vec)
					self._ml_streak = self._ml_streak + 1 if scored["score"] >= 0.5 else 0
				zscores = {}
			ml_flag = scored is not None and self._ml_streak >= self.model.consecutive
			result = self._evaluate(readings, zscores, scored, ml_flag, when)
			self._latest = result
			return dict(result)

	def latest(self) -> dict[str, Any]:
		with self._lock:
			return dict(self._latest)

	def _fallback_zscores(self, readings: dict[str, float | None]) -> dict[str, float]:
		scores: dict[str, float] = {}
		for name, value in readings.items():
			window = list(self._windows[name])[-FEATURE_WINDOW * 5 :]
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
		scored: dict | None,
		ml_flag: bool,
		when: datetime,
	) -> dict[str, Any]:
		if all(value is None for value in readings.values()):
			return self._empty_result()

		temp = readings["temperature"]
		humi = readings["humidity"]
		light = readings["light"]
		events: dict[str, float] = {}
		details: list[str] = []

		if temp is not None and temp > NORMAL_TEMP_MAX:
			events["high_temperature"] = _ratio_over(temp, NORMAL_TEMP_MAX, 10.0)
			details.append(f"Nhiệt độ {temp:.1f}°C > {NORMAL_TEMP_MAX:g}°C")
		elif temp is not None and temp < NORMAL_TEMP_MIN:
			events["low_temperature"] = 0.2
			details.append(f"Nhiệt độ {temp:.1f}°C < {NORMAL_TEMP_MIN:g}°C")
		if humi is not None and humi < NORMAL_HUMI_MIN:
			events["low_humidity"] = 0.5
			details.append(f"Độ ẩm {humi:.1f}% < {NORMAL_HUMI_MIN:g}%")
		elif humi is not None and humi > NORMAL_HUMI_MAX:
			events["high_humidity"] = 0.3
			details.append(f"Độ ẩm {humi:.1f}% > {NORMAL_HUMI_MAX:g}%")
		if light is not None and light < LIGHT_MIN_PERCENT:
			events["low_light"] = 0.1
			details.append(f"Ánh sáng {light:.0f}% < {LIGHT_MIN_PERCENT:g}%")

		if ml_flag and scored is not None:
			events["ml_anomaly"] = max(0.5, scored["score"])
			hint = FEATURE_HINTS_VI.get(scored["top_feature"], scored["top_feature"])
			details.append(f"Mô hình AI: {hint} (điểm {scored['score']:.2f})")
		elif zscores:
			name, z = max(zscores.items(), key=lambda item: abs(item[1]))
			if abs(z) >= AI_ZSCORE_ALERT:
				events["sudden_change"] = min(0.9, 0.5 + 0.1 * (abs(z) - AI_ZSCORE_ALERT))
				details.append(f"{name} lệch {z:+.1f} độ lệch chuẩn so với các mẫu gần đây")

		event = next(code for code in EVENT_PRIORITY if code in events or code == "normal")
		score = round(max(events.values(), default=0.0), 2)
		if score >= 0.8:
			status = "critical"
		elif score >= 0.4:
			status = "warning"
		else:
			status = "normal"
		message = EVENT_MESSAGES_VI[event]
		if event == "ml_anomaly" and scored is not None:
			message = f"{message}: {FEATURE_HINTS_VI.get(scored['top_feature'], scored['top_feature'])}"
		if status == "normal" and event != "normal":
			# informational only (cool, humid, dark): keep the overall message calm
			message = f"{EVENT_MESSAGES_VI['normal']} ({EVENT_MESSAGES_VI[event].lower()})"

		return {
			"status": status,
			"score": score,
			"event": event,
			"message": message,
			"details": details,
			"readings": {k: v for k, v in readings.items() if v is not None},
			"ml": self._ml_info(scored, ml_flag),
			"tinyml": self._tinyml,
			"ts": when.astimezone(UTC).isoformat(),
		}
