"""Action summaries kept in RAM for follow-up control ("turn off what you just turned on")."""

from __future__ import annotations

import threading
from collections import deque
from typing import Any

from schemas import ActionSummary

MAX_SUMMARIES = 500


class ActionSummaryStore:
	def __init__(self) -> None:
		self._items: deque = deque(maxlen=MAX_SUMMARIES)
		self._lock = threading.Lock()

	def insert(self, summary: ActionSummary) -> bool:
		with self._lock:
			self._items.append(summary.model_dump(mode="python"))
		return True

	def recent_for_session(
		self,
		session_id: str,
		user_id: str,
		limit: int,
	) -> list[dict[str, Any]]:
		with self._lock:
			matches = [
				item
				for item in self._items
				if item.get("session_id") == session_id and item.get("user_id") == user_id
			]
		matches.sort(key=lambda item: item.get("timestamp") or 0, reverse=True)
		return matches[:limit]
