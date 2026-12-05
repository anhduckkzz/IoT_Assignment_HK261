"""HEAR gateway configuration, read from the .env file at the repository root."""

import os
from pathlib import Path

from dotenv import load_dotenv

_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(dotenv_path=_ROOT / ".env")


def env_int(name: str, default: int) -> int:
	try:
		return int(os.getenv(name))
	except (TypeError, ValueError):
		return default


def env_float(name: str, default: float) -> float:
	try:
		return float(os.getenv(name))
	except (TypeError, ValueError):
		return default


# ===================== LLM (assistant.py) =====================
# OPENROUTER_MODEL / OPENROUTER_FALLBACK_MODEL are read in assistant.py (free models).
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")


# ===================== MQTT (local broker on the gateway PC) =====================
def env_mode() -> str:
	"""sim: simulator / replay; real: physical board."""
	raw = (os.getenv("MODE", "sim") or "sim").strip().lower()  # "auto" starts as sim, see core/data_source.py
	return "real" if raw in {"real", "hardware", "device"} else "sim"


MODE = env_mode()
MQTT_BROKER = os.getenv("MQTT_BROKER", "127.0.0.1")
MQTT_BROKER_BIND_HOST = os.getenv("MQTT_BROKER_BIND_HOST", "0.0.0.0")
MQTT_PORT = env_int("MQTT_PORT", 1883)
TOPIC_ATTRIBUTES = os.getenv("TOPIC_ATTRIBUTES", "v1/devices/me/attributes")
MQTT_SUBSCRIBE_TOPIC = os.getenv("MQTT_SUBSCRIBE_TOPIC", "v1/devices/me/telemetry")
MQTT_RPC_REQUEST_TOPIC_PREFIX = os.getenv("MQTT_RPC_REQUEST_TOPIC_PREFIX", "v1/devices/me/rpc/request").rstrip("/")


# ===================== Gateway AI (T09) =====================
# Same limits as the CoreIOT alarms. Light is a percentage (0..100); no gas sensor.
NORMAL_TEMP_MIN = env_float("NORMAL_TEMP_MIN", 25.0)
NORMAL_TEMP_MAX = env_float("NORMAL_TEMP_MAX", 35.0)
NORMAL_HUMI_MIN = env_float("NORMAL_HUMI_MIN", 30.0)
NORMAL_HUMI_MAX = env_float("NORMAL_HUMI_MAX", 80.0)
LIGHT_MIN_PERCENT = env_float("LIGHT_MIN_PERCENT", 10.0)

AI_RESULT_TOPIC = os.getenv("AI_RESULT_TOPIC", "hear/ai/result")
AI_PUBLISH_INTERVAL_SECONDS = env_float("AI_PUBLISH_INTERVAL_SECONDS", 10.0)
# Only used when the trained model (models/anomaly_iforest.joblib, AI_MODEL_PATH) is unavailable.
AI_ZSCORE_ALERT = env_float("AI_ZSCORE_ALERT", 3.0)
