"""In-memory telemetry history (ring buffer), used instead of a database.

MQTTManager appends every telemetry snapshot. The chat assistant reads windows
from it ("was it above 30 degC in the last 5 minutes?") and the dashboard API
serves charts from it. Default size: 17,280 points = 24 h at one point / 5 s.
History is lost when the API restarts.
"""

from __future__ import annotations

import copy
import os
import threading
from collections import deque
from datetime import UTC, datetime
from typing import Any

DEFAULT_MAX_POINTS = int(os.getenv("TELEMETRY_HISTORY_MAX_POINTS", "17280"))


class TelemetryHistory:
	def __init__(self, max_points: int = DEFAULT_MAX_POINTS) -> None:
		self._points: deque[dict[str, Any]] = deque(maxlen=max(10, max_points))
		self._lock = threading.Lock()
		self._seq = 0

	def append(self, snapshot: dict[str, Any], recorded_at: datetime | None = None) -> dict:
		point = {
			"recorded_at": recorded_at or datetime.now(UTC),
			"sensors": copy.deepcopy(snapshot.get("sensors") or {}),
			"devices": copy.deepcopy(snapshot.get("devices") or {}),
			"network": copy.deepcopy(snapshot.get("network") or {}),
			"runtime": copy.deepcopy(snapshot.get("runtime") or {}),
			"ai": copy.deepcopy(snapshot.get("ai") or {}),
		}
		with self._lock:
			self._seq += 1
			point["seq"] = self._seq
			self._points.append(point)
		return point

	def latest(self) -> dict[str, Any] | None:
		with self._lock:
			return copy.deepcopy(self._points[-1]) if self._points else None

	def window(
		self,
		*,
		since: datetime | None = None,
		until: datetime | None = None,
		limit: int | None = None,
	) -> list[dict[str, Any]]:
		"""Points in [since, until], oldest first, at most `limit` (newest kept)."""
		with self._lock:
			points = [
				p
				for p in self._points
				if (since is None or p["recorded_at"] >= since)
				and (until is None or p["recorded_at"] <= until)
			]
		if limit is not None and limit > 0:
			points = points[-limit:]
		return copy.deepcopy(points)

	def __len__(self) -> int:
		with self._lock:
			return len(self._points)
