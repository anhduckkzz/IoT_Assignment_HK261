from __future__ import annotations

import os
import threading
from pathlib import Path

from dotenv import load_dotenv

from core.logger import log_hera

YELLOW = "\033[93m"
RESET = "\033[0m"

DEFAULT_SETTINGS = {
	"provider": "openrouter",
	"models": {
		"ollama": {
			"orchestratorModel": "qwen2.5:1.5b",
			"deviceControlModel": "qwen2.5:7b",
			"sensorAnalysisModel": "qwen2.5:7b",
			"anomalyExpertModel": "qwen2.5:7b",
		},
		"openrouter": {
			"orchestratorModel": "qwen/qwen-2.5-7b-instruct",
			"deviceControlModel": "qwen/qwen-2.5-7b-instruct",
			"sensorAnalysisModel": "qwen/qwen-2.5-7b-instruct",
			"anomalyExpertModel": "qwen/qwen-2.5-7b-instruct",
		},
	},
}

MODEL_FIELDS = (
	"orchestratorModel",
	"deviceControlModel",
	"sensorAnalysisModel",
	"anomalyExpertModel",
)


def deep_merge(default: dict, override: dict) -> dict:
	result = dict(default)
	for key, value in override.items():
		if key in result and isinstance(result[key], dict) and isinstance(value, dict):
			result[key] = deep_merge(result[key], value)
		else:
			result[key] = value
	return result


def env_to_settings() -> dict:
	"""Provider and model names from .env (LLM_PROVIDER, OLLAMA_*_MODEL, ...)."""
	settings: dict = {"models": {"ollama": {}, "openrouter": {}}}
	provider = (os.getenv("LLM_PROVIDER") or "").strip().lower()
	if provider in {"ollama", "openrouter"}:
		settings["provider"] = provider
	env_names = {
		"orchestratorModel": "ORCHESTRATOR_MODEL",
		"deviceControlModel": "DEVICE_CONTROL_MODEL",
		"sensorAnalysisModel": "SENSOR_ANALYSIS_MODEL",
		"anomalyExpertModel": "ANOMALY_EXPERT_MODEL",
	}
	for prov in ("ollama", "openrouter"):
		for field, suffix in env_names.items():
			value = os.getenv(f"{prov.upper()}_{suffix}")
			if value:
				settings["models"][prov][field] = value.strip()
	return settings


def prune_settings(settings: dict) -> dict:
	provider = settings.get("provider")
	result = {
		"provider": provider
		if provider in {"ollama", "openrouter"}
		else DEFAULT_SETTINGS["provider"],
		"models": {},
	}
	models = settings.get("models") if isinstance(settings.get("models"), dict) else {}
	for provider in ("ollama", "openrouter"):
		provider_models = (
			models.get(provider) if isinstance(models.get(provider), dict) else {}
		)
		result["models"][provider] = {
			field: value
			for field, value in provider_models.items()
			if field in MODEL_FIELDS
		}
	return result


class RuntimeSettingsStore:
	"""Model/provider settings kept in memory (no database).

	Starts from DEFAULT_SETTINGS + .env and can be changed at runtime through
	PUT /api/settings/models; changes last until the API restarts.
	"""

	def __init__(self) -> None:
		root_env_path = Path(__file__).resolve().parents[3] / ".env"
		load_dotenv(dotenv_path=root_env_path)
		self.lock = threading.Lock()
		self.cache = deep_merge(DEFAULT_SETTINGS, env_to_settings())

	def get(self) -> dict:
		with self.lock:
			return deep_merge({}, self.cache)

	def update(self, settings: dict) -> dict:
		"""Apply new provider/models (already pruned) and log a provider switch."""
		with self.lock:
			prev_provider = self.cache.get("provider")
			self.cache = deep_merge(self.cache, prune_settings(settings))
			current_provider = self.cache.get("provider")
			if current_provider != prev_provider:
				log_hera(f"Model provider switched: {prev_provider} → {current_provider}")
			return deep_merge({}, self.cache)

	def get_provider(self) -> str:
		return self.get()["provider"]

	def get_model(self, provider: str, field: str) -> str:
		settings = self.get()
		return settings["models"].get(provider, {}).get(field, "")

	def get_active_model(self, field: str) -> str:
		settings = self.get()
		provider = settings["provider"]
		return settings["models"].get(provider, {}).get(field, "")

	def refresh_and_log(self) -> dict:
		return self.get()


runtime_settings = RuntimeSettingsStore()
