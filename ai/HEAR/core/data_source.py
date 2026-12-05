"""Real / sim selection for HEAR.

Telemetry from the local MQTT broker (board directly, or through the gateway) is REAL.
replay_telemetry.py marks its samples "simulated", so they are SIM. When nothing arrives,
HEAR generates its own values (SIM) and switches back to REAL as soon as the board is seen.

MODE in .env:
  auto (default): board seen in the last REAL_FRESH_SECONDS -> real, otherwise sim
  real: never generates values
  sim:  everything counts as sim
"""

from __future__ import annotations

import math
import os
import random
import threading
import time

REAL_FRESH_SECONDS = float(os.getenv("REAL_FRESH_SECONDS", "30") or 30)
POLL_SECONDS = 3.0


def env_mode_setting() -> str:
	raw = (os.getenv("MODE", "") or "").strip().lower()
	if raw in {"real", "hardware", "device"}:
		return "real"
	if raw == "sim":
		return "sim"
	return "auto"


class DataSource:
	def __init__(self, mqtt) -> None:
		self.mqtt = mqtt
		self.setting = env_mode_setting()
		self.mode = "real" if self.setting == "real" else "sim"
		self.reason = ""
		self._overrides: dict[str, float] = {}
		self._stop = threading.Event()
		self._tick = 0

	def start(self) -> None:
		threading.Thread(target=self._run, name="hear-data-source", daemon=True).start()

	def stop(self) -> None:
		self._stop.set()

	def set_override(self, sensor: str, value: float) -> None:
		self._overrides[sensor] = value

	def status(self) -> dict:
		return {"mode": self.mode, "setting": self.setting, "reason": self.reason}

	def _run(self) -> None:
		while not self._stop.is_set():
			try:
				self._step()
			except Exception as exc:  # noqa: BLE001
				print(f"[ WARNING ] data source: {exc}")
			self._stop.wait(POLL_SECONDS)

	def _step(self) -> None:
		seen = time.time() - self.mqtt.last_local_real < REAL_FRESH_SECONDS
		if self.setting == "real":
			new_mode, self.reason = "real", ("board telemetry seen" if seen else "MODE=real, waiting for the board")
		elif self.setting == "sim":
			new_mode, self.reason = "sim", "MODE=sim"
		elif seen:
			new_mode, self.reason = "real", "board telemetry seen"
		else:
			new_mode, self.reason = "sim", "no recent board telemetry"
		if new_mode != self.mode:
			print(f"[ INFO ] Mode -> {new_mode.upper()} ({self.reason})")
		self.mode = new_mode
		if new_mode == "sim":
			self._mock_if_idle()

	def _mock_if_idle(self) -> None:
		"""Built-in simulator: only when nothing else (replay, local broker) feeds telemetry."""
		if time.time() - self.mqtt.last_local_ingest < 15:
			return
		self._tick += 1
		t = self._tick
		values = {
			"temperature": round(29 + 2.5 * math.sin(t / 20) + random.uniform(-0.2, 0.2), 1),
			"humidity": round(62 + 6 * math.sin(t / 30) + random.uniform(-0.5, 0.5), 1),
			"light": round(55 + 20 * math.sin(t / 40) + random.uniform(-1, 1), 1),
		}
		values.update({k: v for k, v in self._overrides.items() if k in values})
		self.mqtt.ingest_telemetry(values, "mock", "sim", local=False)
