import sys
from pathlib import Path

# Must setup sys.path BEFORE importing HEAR modules (ai/HEAR)
HEAR_DIR = Path(__file__).resolve().parents[1]
if str(HEAR_DIR) not in sys.path:
	sys.path.insert(0, str(HEAR_DIR))

import copy
import json
import random
import threading
import time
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
from telemetry.history import TelemetryHistory

class MQTTManager:
	def __init__(
		self,
		broker_address=None,
		port=None,
		broker_bind_host=None,
	):
		self.broker_address = broker_address or MQTT_BROKER
		self.port = port if port is not None else MQTT_PORT
		self.broker_bind_host = broker_bind_host or MQTT_BROKER_BIND_HOST
		# Telemetry history in RAM (no database): charts, assistant time windows
		self.history = TelemetryHistory()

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
		# (fan_state, rgb_state) after each setStateXXX RPC.
		self.attribute_device_states: dict[str, bool] = {}
		# RPC responses published by the board on v1/devices/me/rpc/response/<id>
		self._rpc_responses: dict[str, str] = {}
		self._rpc_cond = threading.Condition()
		# Set by api_server: real (CoreIOT) / sim selection. None = plain MODE from .env.
		self.data_source = None
		self.last_local_ingest = 0.0
		self.last_local_real = 0.0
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
		neo_led = cls._mapping(cls._first_present(devices.get("neo_led"), devices.get("neo")))
		mini_fan = cls._mapping(cls._first_present(devices.get("mini_fan"), devices.get("fan")))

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
			# Board actuators: RGB LED, mini fan (on/off). States usually
			# arrive as client attributes (rgb_state, ...) and are merged in later.
			"devices": {
				"neo_led": {
					"status": cls._bool_value(
						cls._first_present(
							neo_led.get("status"),
							devices.get("neo_led_status"),
							payload.get("rgb_state"),
						)
					),
				},
				"mini_fan": {
					"status": cls._bool_value(
						cls._first_present(
							mini_fan.get("status"),
							devices.get("mini_fan_status"),
							payload.get("fan_state"),
						)
					),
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
				# On-board TinyML result (firmware, ml/): 0 normal, 1 heat_fire, 2 sensor_fault
				"tinyml": {
					"class": cls._number_value(payload.get("anomaly_class")),
					"label": payload.get("anomaly_label"),
					"confidence": cls._number_value(payload.get("anomaly_conf")),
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
		client.subscribe("v1/devices/me/rpc/response/+", qos=0)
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
				# replay_telemetry.py marks its samples "simulated"; anything else on the local
				# broker is the board (directly or through the gateway) and counts as real
				simulated = bool(parsed.pop("simulated", False)) if isinstance(parsed, dict) else False
				force_sim = bool(self.data_source and self.data_source.setting == "sim") or MODE == "sim" and not self.data_source
				kind = "sim" if simulated or force_sim else "real"
				self.ingest_telemetry(parsed, "mqtt", kind, topic=topic)
			except Exception as e:
				print("JSON parse error:", e)

		elif topic == TOPIC_ATTRIBUTES:
			self._handle_attributes(payload)

		elif "response" in topic:
			print(f"[ OK ] [Feedback circuit] Topic: {topic} | Data: {payload}")
			with self._rpc_cond:
				self._rpc_responses[topic.rsplit("/", 1)[-1]] = payload
				self._rpc_cond.notify_all()
		else:
			pass

	@property
	def mode(self) -> str:
		"""Current data source kind: 'real' (board via CoreIOT) or 'sim'."""
		return self.data_source.mode if self.data_source else MODE

	def ingest_telemetry(self, parsed: dict, source: str, kind: str, *, topic: str = "", local: bool = True) -> None:
		"""One telemetry sample (local broker, CoreIOT cloud or built-in simulator) enters here."""
		observed_at = datetime.now(UTC)
		if local and source == "mqtt":
			self.last_local_ingest = time.time()
			if kind == "real":
				self.last_local_real = time.time()
		self.latest_sensor_data = self._normalize_sensor_payload(parsed)
		self._apply_attribute_device_states()
		for listener in list(self._telemetry_listeners):
			try:
				listener(self.latest_sensor_data)
			except Exception as e:
				print(f"[ WARNING ] Telemetry listener failed: {e}")
		self.latest_sensor_data["last_seen_at"] = observed_at.isoformat()
		self.latest_sensor_data["source_topic"] = topic or source
		self.latest_sensor_data["runtime"] = {"mode": kind, "source": source, "source_kind": kind}
		self.history.append(self.latest_sensor_data, recorded_at=observed_at)

	def _handle_attributes(self, payload: str) -> None:
		"""Store fan_state / rgb_state reported by the firmware."""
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
		"""Merge attribute states into devices so HEAR and the API can read them."""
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
		"""Publish a JSON payload on the local broker (e.g. hear/ai/result)."""
		self.client.publish(topic, json.dumps(payload, ensure_ascii=False), qos=qos)

	# --- Control functions (API for other files to call) ---
	def connect_client_only(self):
		"""Chỉ kết nối MQTT client, không tự chạy broker nội bộ."""
		self.client.connect(self.broker_address, self.port)
		self.client.loop_start()

	# Alias for HEAR compatibility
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
		return request_id

	def wait_rpc_response(self, request_id, timeout: float = 3.0) -> str | None:
		"""Wait until the board answers RPC request_id; None if it does not answer in time."""
		key = str(request_id)
		deadline = time.monotonic() + timeout
		with self._rpc_cond:
			while key not in self._rpc_responses:
				remaining = deadline - time.monotonic()
				if remaining <= 0:
					return None
				self._rpc_cond.wait(remaining)
			return self._rpc_responses.pop(key)

	# Alias for HEAR compatibility
	def publish_rpc(self, method: str, params):
		"""Alias for send_rpc_command() - used by HEAR. Returns the request id."""
		return self.send_rpc_command(method, params)

	def get_sensor_snapshot(self) -> dict:
		"""Return a copy of the current sensor state - used by HEAR"""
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
	print("Run the HEAR API with: python ai/HEAR/api_server.py")
