"""Session thread memory kept in RAM (no database)."""

from __future__ import annotations

import threading
from collections import defaultdict, deque
from typing import Any

from schemas import SessionTurn


class SessionStore:
	"""Last `turn_limit` turns per (session_id, user_id); cleared on restart."""

	def __init__(self, *, turn_limit: int) -> None:
		self.turn_limit = max(1, turn_limit)
		self._threads: dict[tuple[str, str], deque] = defaultdict(
			lambda: deque(maxlen=self.turn_limit)
		)
		self._lock = threading.Lock()

	def append_turn(self, turn: SessionTurn) -> bool:
		with self._lock:
			self._threads[(turn.session_id, turn.user_id)].append(
				turn.model_dump(mode="python")
			)
		return True

	def get_recent_turns(
		self, session_id: str, user_id: str, limit: int = 8
	) -> list[dict[str, Any]]:
		with self._lock:
			turns = list(self._threads.get((session_id, user_id), ()))
		return turns[-limit:] if limit > 0 else []
