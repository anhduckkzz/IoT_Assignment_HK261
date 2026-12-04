import sys
from pathlib import Path

# Must setup sys.path BEFORE importing HERA modules (ai/HERA)
HERA_DIR = Path(__file__).resolve().parents[1]
if str(HERA_DIR) not in sys.path:
	sys.path.insert(0, str(HERA_DIR))

import copy
import json
import os
import random
from datetime import UTC, datetime


import paho.mqtt.client as mqtt

from config import (
	MODE,
	MQTT_BROKER,
	MQTT_BROKER_BIND_HOST,
	MQTT_PORT,
	MQTT_RPC_REQUEST_TOPIC_PREFIX,
	MQTT_SUBSCRIBE_TOPIC,
	TOPIC_ATTRIBUTES,
)
from domain.devices.device_catalog import DEVICE_STATE_ATTRIBUTES

try:
	import sys as _sys
	_hera_path = str(Path(__file__).resolve().parents[1])
	if _hera_path not in _sys.path:
		_sys.path.insert(0, _hera_path)
	from core.runtime_settings import runtime_settings as _runtime_settings
	_SETTINGS_AVAILABLE = True
except Exception as _e:
	_SETTINGS_AVAILABLE = False
	_runtime_settings = None


def _env_bool(name: str, default: bool) -> bool:
	raw = os.getenv(name)
	if raw is None:
		return default
	return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
	raw = os.getenv(name)
	if raw is None:
		return default
	try:
		return int(raw.strip())
	except ValueError:
		return default


ENABLE_MONGODB = _env_bool("MQTT_ENABLE_MONGODB", False)
TELEMETRY_DB_DEBUG = _env_bool("TELEMETRY_DB_DEBUG", False)
TELEMETRY_BUCKET_SECONDS = max(_env_int("TELEMETRY_BUCKET_SECONDS", 5), 1)
MONGODB_URI = os.getenv("MONGODB_URI", "mongodb://localhost:27017")
MONGODB_DB = os.getenv("MONGODB_DB", "HERA")
MONGODB_COLLECTION = os.getenv("MONGODB_COLLECTION", "telemetry_points")

collection = None
devices_collection = None

try:
	from pymongo import MongoClient
except ImportError:
	MongoClient = None


def connect_mongo_collections():
	if MongoClient is None:
		print(
			"[ WARNING ] Missing 'pymongo' package. "
			"MQTT will continue to run, only telemetry persistence to MongoDB is disabled."
		)
		return None, None

	try:
		mongo_client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=1500)
		# Ping to fail-fast if MongoDB is not running locally
		mongo_client.admin.command("ping")
		db = mongo_client[MONGODB_DB]
		return db[MONGODB_COLLECTION], db["devices"]
	except Exception as e:
		print(
			f"[ WARNING ] Cannot connect to MongoDB ({e}). "
			"MQTT will continue to run, only telemetry persistence to MongoDB is disabled."
		)
		return None, None


if ENABLE_MONGODB:
	collection, devices_collection = connect_mongo_collections()


def floor_datetime_to_bucket(value: datetime) -> datetime:
	timestamp = int(value.timestamp())
	bucket_timestamp = timestamp - (timestamp % TELEMETRY_BUCKET_SECONDS)
	return datetime.fromtimestamp(bucket_timestamp, tz=UTC)


class MQTTManager:
	def __init__(
		self,
		broker_address=None,
		port=None,
		broker_bind_host=None,
		*,
		persist_telemetry: bool | None = None,
	):
		self.broker_address = broker_address or MQTT_BROKER
		self.port = port if port is not None else MQTT_PORT
		self.broker_bind_host = broker_bind_host or MQTT_BROKER_BIND_HOST
		self.persist_telemetry = (
			ENABLE_MONGODB if persist_telemetry is None else bool(persist_telemetry)
		)
		self.collection = collection
		self.devices_collection = devices_collection
		if self.persist_telemetry and (
			self.collection is None or self.devices_collection is None
		):
			self.collection, self.devices_collection = connect_mongo_collections()

		if self.persist_telemetry and self.collection is None:
			print(
				"[ INFO ] Telemetry persistence disabled. "
				"Application still receives MQTT data normally."
			)

		# Initialize Client
		self.client = mqtt.Client()
		# Attach callback functions
		self.client.on_connect = self.on_connect
		self.client.on_message = self.on_message
		self.client.on_subscribe = self.on_subscribe
		self.client.on_publish = self.on_publish
		self.latest_sensor_data = {}
		# Callbacks fed with every normalized telemetry snapshot (AI event detector)
		self._telemetry_listeners: list = []
		# On/off states reported by the firmware as client attributes
		# (fan_state, relay_state, rgb_state) after each setStateXXX RPC.
		self.attribute_device_states: dict[str, bool] = {}
		self.telemetry_insert_count = 0
		# self.latest_sensor_data = {"temperature": "25"}

	@staticmethod
	def _mapping(value: object) -> dict:
		return value if isinstance(value, dict) else {}

	@staticmethod
	def _first_present(*values):
		for value in values:
			if value is not None:
				return value
		return None

	@classmethod
	def _scalar_value(cls, value):
		if isinstance(value, dict):
			return value.get("value")
		return value

	@classmethod
	def _number_value(cls, value):
		value = cls._scalar_value(value)
		if isinstance(value, bool) or value is None:
			return None
		if isinstance(value, int | float):
			return value
		if isinstance(value, str):
			try:
				return float(value.strip())
			except ValueError:
				return None
		return None

	@classmethod
	def _bool_value(cls, value):
		value = cls._scalar_value(value)
		if isinstance(value, bool):
			return value
		if isinstance(value, int | float):
			if value == 1:
				return True
			if value == 0:
				return False
		if isinstance(value, str):
			normalized = value.strip().lower()
			if normalized in {"1", "true", "on", "active"}:
				return True
			if normalized in {"0", "false", "off", "inactive"}:
				return False
		return None

	@classmethod
	def _normalize_sensor_payload(cls, payload: dict) -> dict:
		if not isinstance(payload, dict):
			return {}

		network = cls._mapping(payload.get("network"))
		devices = cls._mapping(payload.get("devices"))
		sensors = cls._mapping(payload.get("sensors"))
		dht20 = cls._mapping(cls._first_present(sensors.get("dht20"), sensors.get("dht")))
		led = cls._mapping(devices.get("led"))
		neo_led = cls._mapping(cls._first_present(devices.get("neo_led"), devices.get("neo")))
		ws2812 = cls._mapping(devices.get("ws2812"))
		relay = cls._mapping(devices.get("relay"))
		mini_fan = cls._mapping(cls._first_present(devices.get("mini_fan"), devices.get("fan")))
		gas = cls._mapping(sensors.get("gas"))

		return {
			"network": {
				"wifi_connected": cls._bool_value(
					cls._first_present(network.get("wifi_connected"), payload.get("wifi_connected"))
				),
				"wifi_rssi": cls._number_value(
					cls._first_present(network.get("wifi_rssi"), payload.get("wifi_rssi"))
				),
				"wifi_ip": cls._first_present(network.get("wifi_ip"), payload.get("wifi_ip")),
				"mqtt_connected": cls._bool_value(
					cls._first_present(network.get("mqtt_connected"), payload.get("mqtt_connected"))
				),
				"uptime_ms": cls._number_value(
					cls._first_present(network.get("uptime_ms"), payload.get("uptime_ms"))
				),
			},
			"devices": {
				"led": {
					**led,
					"status": cls._bool_value(
						cls._first_present(
							led.get("status"),
							devices.get("led_status"),
							payload.get("led_state"),
						)
					),
					"brightness": cls._number_value(
						cls._first_present(
							led.get("brightness"),
							devices.get("led_brightness"),
							payload.get("led_brightness"),
						)
					),
					"voltage": cls._number_value(led.get("voltage")),
				},
				"neo_led": {
					**neo_led,
					"status": cls._bool_value(
						cls._first_present(
							neo_led.get("status"),
							devices.get("neo_led_status"),
							payload.get("neo_led_state"),
						)
					),
					"brightness": cls._number_value(
						cls._first_present(neo_led.get("brightness"), devices.get("strip_brightness"))
					),
					"color": cls._first_present(neo_led.get("color"), devices.get("neo_led_color")),
					"voltage": cls._number_value(neo_led.get("voltage")),
				},
				"ws2812": {
					**ws2812,
					"status": cls._bool_value(
						cls._first_present(ws2812.get("status"), devices.get("ws2812_status"))
					),
					"brightness": cls._number_value(
						cls._first_present(ws2812.get("brightness"), devices.get("ws2812_brightness"))
					),
					"color": ws2812.get("color"),
					"voltage": cls._number_value(ws2812.get("voltage")),
				},
				"relay": {
					**relay,
					"status": cls._bool_value(
						cls._first_present(relay.get("status"), devices.get("relay_status"))
					),
					"voltage": cls._number_value(relay.get("voltage")),
				},
				"mini_fan": {
					**mini_fan,
					"status": cls._bool_value(
						cls._first_present(mini_fan.get("status"), devices.get("mini_fan_status"))
					),
					"speed": cls._number_value(
						cls._first_present(mini_fan.get("speed"), devices.get("fan_speed"))
					),
					"voltage": cls._number_value(mini_fan.get("voltage")),
				},
			},
			"sensors": {
				"dht20": {
					**dht20,
					"temperature": cls._number_value(
						cls._first_present(
							dht20.get("temperature"),
							sensors.get("temperature"),
							payload.get("temperature"),
							payload.get("temp"),
						)
					),
					"humidity": cls._number_value(
						cls._first_present(
							dht20.get("humidity"),
							sensors.get("humidity"),
							payload.get("humidity"),
							payload.get("humi"),
						)
					),
					"voltage": cls._number_value(dht20.get("voltage")),
				},
				"light": {
					**cls._mapping(sensors.get("light")),
					"value": cls._number_value(
						cls._first_present(sensors.get("light"), payload.get("light"), payload.get("lux"))
					),
					"voltage": cls._number_value(cls._mapping(sensors.get("light")).get("voltage")),
				},
				"gas": {
					**gas,
					"value": cls._number_value(
						cls._first_present(
							gas.get("value"),
							sensors.get("gas"),
							sensors.get("gas_ppm"),
							payload.get("gas_ppm"),
							payload.get("gasPpm"),
							payload.get("gas"),
						)
					),
					"detected": cls._bool_value(
						cls._first_present(
							gas.get("detected"),
							gas.get("gas_detected"),
							sensors.get("gas_detected"),
							payload.get("gas_detected"),
							payload.get("gasDetected"),
						)
					),
					"voltage": cls._number_value(gas.get("voltage")),
				},
			},
		}

	@property
	def sensor_state(self) -> dict:
		"""Compatibility property - returns latest_sensor_data"""
		return self.latest_sensor_data

	# --- Client callback functions ---
	def on_connect(self, client, userdata, flags, rc):
		client.subscribe(MQTT_SUBSCRIBE_TOPIC, qos=0)
		client.subscribe(TOPIC_ATTRIBUTES, qos=0)
		# Upon connection, subscribe to all topics (#)
		# print("[ OK ] Client Connected.")

	def on_subscribe(self, client, userdata, mid, granted_qos):
		# Do smth ?
		# print("[ OK ] Subscribed successfully.")
		pass

	def on_message(self, client, userdata, msg):
		topic = msg.topic
		payload = msg.payload.decode("utf-8")

		if "telemetry" in topic:
			# Log sensor data received from ESP32 (for debugging)
			# print(f"[ INFO ] [Sensor data] {payload}")
			try:
				parsed = json.loads(payload)
				observed_at = datetime.now(UTC)
				chart_recorded_at = floor_datetime_to_bucket(observed_at)
				self.latest_sensor_data = self._normalize_sensor_payload(parsed)
				self._apply_attribute_device_states()
				for listener in list(self._telemetry_listeners):
					try:
						listener(self.latest_sensor_data)
					except Exception as e:
						print(f"[ WARNING ] Telemetry listener failed: {e}")
				self.latest_sensor_data["last_seen_at"] = observed_at.isoformat()
				self.latest_sensor_data["source_topic"] = topic
				self.latest_sensor_data["runtime"] = {
					"mode": MODE,
					"source": "mqtt",
					"source_kind": "sim" if MODE == "sim" else "real",
				}

				if (
					self.persist_telemetry
					and self.collection is not None
					and self.devices_collection is not None
				):
					try:
						current_user_id = None
						try:
							device_info = self.devices_collection.find_one(
								{"device_id": "device_0001"}
							)
							if device_info:
								current_user_id = device_info.get("current_user_id")
						except Exception as e:
							print(f"[ WARNING ] Could not fetch device owner: {e}")

						doc = {
							"recorded_at": observed_at,
							"chart_recorded_at": chart_recorded_at,
							"metadata": {
								"device_id": "device_0001",
								"env_id": "env_0001",
								"user_id": current_user_id,
								"telemetry_bucket_seconds": TELEMETRY_BUCKET_SECONDS,
								"source": "mqtt_manager",
								"mode": MODE,
							},
							**{
								k: v
								for k, v in self.latest_sensor_data.items()
								if v is not None
							},
						}

						self.collection.insert_one(doc)
						self.telemetry_insert_count += 1
						if TELEMETRY_DB_DEBUG or self.telemetry_insert_count == 1:
							print(
								"[ INFO ] [Database] Inserted telemetry "
								f"#{self.telemetry_insert_count} "
								f"user_id={current_user_id or 'unclaimed'}"
							)
					except Exception as e:
						print(
							f"[ WARNING ] MongoDB write failed ({e}). "
							"MQTT will continue running, telemetry persistence is temporarily disabled."
						)
						self.persist_telemetry = False

			except Exception as e:
				print("JSON parse error:", e)

		elif topic == TOPIC_ATTRIBUTES:
			self._handle_attributes(payload)

		elif "response" in topic:
			print(f"[ OK ] [Feedback circuit] Topic: {topic} | Data: {payload}")
		else:
			pass

	def _handle_attributes(self, payload: str) -> None:
		"""Store fan_state / relay_state / rgb_state reported by the firmware."""
		try:
			parsed = json.loads(payload)
		except Exception as e:
			print("Attributes JSON parse error:", e)
			return
		if not isinstance(parsed, dict):
			return
		for attribute, device_key in DEVICE_STATE_ATTRIBUTES.items():
			state = self._bool_value(parsed.get(attribute))
			if state is not None:
				self.attribute_device_states[device_key] = state
		self._apply_attribute_device_states(overwrite=True)

	def _apply_attribute_device_states(self, *, overwrite: bool = False) -> None:
		"""Merge attribute states into devices so HERA and the API can read them."""
		if not self.attribute_device_states:
			return
		devices = self.latest_sensor_data.setdefault("devices", {})
		for device_key, state in self.attribute_device_states.items():
			device = devices.get(device_key)
			if not isinstance(device, dict):
				device = {}
				devices[device_key] = device
			if overwrite or device.get("status") is None:
				device["status"] = state

	def on_publish(self, client, userdata, mid):
		pass

	def add_telemetry_listener(self, listener) -> None:
		"""Register fn(snapshot) called after each telemetry message."""
		self._telemetry_listeners.append(listener)

	def publish_json(self, topic: str, payload: dict, qos: int = 0) -> None:
		"""Publish a JSON payload on the local broker (e.g. hera/ai/result)."""
		self.client.publish(topic, json.dumps(payload, ensure_ascii=False), qos=qos)

	# --- Control functions (API for other files to call) ---
	def connect_client_only(self):
		"""Chỉ kết nối MQTT client, không tự chạy broker nội bộ."""
		self.client.connect(self.broker_address, self.port)
		self.client.loop_start()

	# Alias for HERA compatibility
	def connect(self):
		"""Connect the MQTT client (the broker runs separately in gateway/broker)."""
		self.connect_client_only()

	def disconnect(self):
		"""Disconnect MQTT client"""
		if self.client:
			self.client.loop_stop()
			self.client.disconnect()
			print("[ INFO ] MQTT Client disconnected")

	def send_rpc_command(self, method_name, params):
		"""Send commands to ESP32 via MQTT with JSON encoding"""
		request_id = random.randint(1, 10000)  # Generate random ID for each request
		topic = f"{MQTT_RPC_REQUEST_TOPIC_PREFIX}/{request_id}"

		# Encode data as JSON
		payload = {"method": method_name, "params": params}
		json_payload = json.dumps(payload)

		# Publish to MQTT
		self.client.publish(topic, json_payload)
		print(f"[ INFO ] [Backend Send] Topic: {topic} | Data: {json_payload}")

	# Alias for HERA compatibility
	def publish_rpc(self, method: str, params):
		"""Alias for send_rpc_command() - used by HERA"""
		self.send_rpc_command(method, params)

	def get_sensor_snapshot(self) -> dict:
		"""Return a copy of the current sensor state - used by HERA"""
		return copy.deepcopy(self.latest_sensor_data)

	def get_device_snapshot(self) -> dict:
		"""Return a copy of the latest device states."""
		return copy.deepcopy(self.latest_sensor_data.get("devices", {}))

	def get_network_snapshot(self) -> dict:
		"""Return a copy of the latest network state."""
		return copy.deepcopy(self.latest_sensor_data.get("network", {}))

	def get_sensor_readings_snapshot(self) -> dict:
		"""Return a copy of the latest physical sensor readings."""
		return copy.deepcopy(self.latest_sensor_data.get("sensors", {}))


# The local MQTT broker now lives in gateway/broker/broker.py.
if __name__ == "__main__":
	print("Run the broker with: python gateway/broker/broker.py")
	print("Run the HERA API with: python ai/HERA/api_server.py")
