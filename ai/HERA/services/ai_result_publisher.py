"""Publish gateway AI results to MQTT ``hear/ai/result`` (T09).

* Each telemetry sample is analysed by ``EventDetector``; the score is also
  written back into the snapshot as ``sensors.anomaly`` so the chat assistant
  (anomaly analyzer) uses the same result.
* The result is published right away when status or event changes, and again
  every ``AI_PUBLISH_INTERVAL_SECONDS`` as a heartbeat. The CoreIOT gateway
  (coreiot/coreiot_gateway.py) forwards it as telemetry ``ai_status``,
  ``ai_score``, ``ai_event``, ``ai_message``.
* When an abnormal event starts or ends, it is written to the dashboard
  activity log (in RAM, dashboard_api.ActivityLogStore, N06).
"""

from __future__ import annotations

import asyncio
import threading
import time

from config import AI_PUBLISH_INTERVAL_SECONDS, AI_RESULT_TOPIC
from core.logger import log_hera
from services.event_detector import EventDetector

SEVERITY_BY_STATUS = {"critical": "danger", "warning": "warning", "normal": "info"}


def mqtt_payload(result: dict) -> dict:
	"""Flat payload: the gateway keeps scalar fields and prefixes them with ai_."""
	ml = result.get("ml") or {}
	payload = {
		"status": result.get("status"),
		"score": result.get("score"),
		"event": result.get("event"),
		"message": result.get("message"),
		"detail": "; ".join(result.get("details") or []),
	}
	if ml.get("available") and "score" in ml:
		payload["ml_score"] = ml["score"]
	return payload


class AiResultPublisher:
	def __init__(self, mqtt, detector: EventDetector | None = None, activity_logs=None) -> None:
		self.mqtt = mqtt
		self.detector = detector or EventDetector()
		self.activity_logs = activity_logs
		self._last_key: tuple | None = None
		self._last_publish = 0.0
		self._lock = threading.Lock()
		mqtt.add_telemetry_listener(self._on_telemetry)

	# Runs in the paho network thread for every telemetry message.
	def _on_telemetry(self, snapshot: dict) -> None:
		result = self.detector.update(snapshot)
		sensors = snapshot.setdefault("sensors", {})
		sensors["anomaly"] = result["score"]
		snapshot["ai"] = result
		key = (result["status"], result["event"])
		with self._lock:
			changed = key != self._last_key
			previous = self._last_key
			self._last_key = key
		if changed:
			self.publish(result)
			abnormal = {"warning", "critical"}
			if result["status"] in abnormal or (previous and previous[0] in abnormal):
				self._record_activity(result)

	def publish(self, result: dict | None = None) -> None:
		snapshot = self.mqtt.get_sensor_snapshot()
		if snapshot.get("freshness", {}).get("data_fresh") is False:
			return  # Do not heartbeat stale analysis as a new current observation.
		result = result or self.detector.latest()
		if result.get("event") == "no_data":
			return
		self.mqtt.publish_json(AI_RESULT_TOPIC, mqtt_payload(result), qos=1)
		self._last_publish = time.monotonic()

	async def run(self) -> None:
		"""Heartbeat loop started by api_server."""
		log_hera(f"AI result publisher -> {AI_RESULT_TOPIC} every {AI_PUBLISH_INTERVAL_SECONDS:g}s")
		while True:
			await asyncio.sleep(AI_PUBLISH_INTERVAL_SECONDS)
			if time.monotonic() - self._last_publish >= AI_PUBLISH_INTERVAL_SECONDS * 0.9:
				try:
					self.publish()
				except Exception as exc:  # keep the loop alive
					log_hera(f"AI result publish failed: {exc}")

	def _record_activity(self, result: dict) -> None:
		status = result.get("status", "normal")
		body = {
			"target_id": "ai_gateway",
			"device_name": "AI gateway",
			"room": "Whole Home",
			"event_type": "ai_event",
			"trigger_source": "ai_gateway",
			"severity": SEVERITY_BY_STATUS.get(status, "info"),
			"action": "AI Event" if status != "normal" else "AI Recovered",
			"message": f"{result.get('message')}. {'; '.join(result.get('details') or [])}".strip(". "),
			"actor_type": "system",
			"actor_name": "HERA AI",
			"details": {
				"event": result.get("event"),
				"score": result.get("score"),
				"ml_score": (result.get("ml") or {}).get("score"),
				"readings": result.get("readings"),
			},
			"show_on_sidebar": status != "normal",
		}
		if self.activity_logs is not None:
			self.activity_logs.add(body)
