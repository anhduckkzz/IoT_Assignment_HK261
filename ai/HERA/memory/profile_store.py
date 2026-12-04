"""Stable user profile memory (in RAM, empty by default: the dashboard has no login)."""

from __future__ import annotations

from typing import Any


class ProfileStore:
	def __init__(self) -> None:
		self._profiles: dict[str, dict[str, Any]] = {}

	def get_profile(self, user_id: str) -> dict[str, Any]:
		return dict(self._profiles.get(user_id, {}))
