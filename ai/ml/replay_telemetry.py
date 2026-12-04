"""Replay mock telemetry to the local MQTT broker, acting as the board (demo T09).

Publishes rows of ai/ml/data/mock_telemetry.csv (test split, with labelled
anomalies) as firmware telemetry {"temperature", "humidity", "light"} on
v1/devices/me/telemetry, and answers setStateFAN / setStateRELAY / setStateRGB
like the firmware (RPC response + client attributes fan_state, relay_state,
rgb_state). Start it instead of the board to show the gateway AI detecting
anomalies on the web dashboard and on CoreIOT (through coreiot_gateway.py).

Playback starts at the row whose time of day matches the current local time
(the model uses the hour of day), or at a few minutes before the next anomaly
with --anomaly.

Usage:
  python ai/ml/replay_telemetry.py                      # real time, 1 row / 5 s
  python ai/ml/replay_telemetry.py --anomaly sensor_stuck --lead-min 3 --speed 2
"""

from __future__ import annotations

import argparse
import csv
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import paho.mqtt.client as mqtt

LOCAL_TZ = timezone(timedelta(hours=7))
DEFAULT_DATA = Path(__file__).resolve().parent / "data" / "mock_telemetry.csv"
INTERVAL_S = 5


def main() -> int:
	ap = argparse.ArgumentParser()
	ap.add_argument("--data", default=str(DEFAULT_DATA))
	ap.add_argument("--host", default="127.0.0.1")
	ap.add_argument("--port", type=int, default=1883)
	ap.add_argument("--speed", type=float, default=1.0, help="2 = twice as fast")
	ap.add_argument("--anomaly", help="start shortly before the next anomaly of this type (or 'any')")
	ap.add_argument("--lead-min", type=float, default=3.0, help="minutes of normal data before the anomaly")
	a = ap.parse_args()

	path = Path(a.data)
	if not path.exists():
		raise SystemExit(f"{path} not found. Run: python ai/ml/generate_mock_data.py")
	with path.open(encoding="utf-8") as fh:
		rows = [r for r in csv.DictReader(fh) if r["split"] == "test"]

	now = datetime.now(LOCAL_TZ)
	seconds_of_day = now.hour * 3600 + now.minute * 60 + now.second
	start = 0
	for i, r in enumerate(rows):
		t = datetime.fromisoformat(r["ts"]).astimezone(LOCAL_TZ)
		if t.hour * 3600 + t.minute * 60 + t.second >= seconds_of_day:
			start = i
			break
	if a.anomaly:
		lead = int(a.lead_min * 60 / INTERVAL_S)
		ordered = list(range(start, len(rows))) + list(range(0, start))
		for i in ordered:
			kind = rows[i]["anomaly_type"]
			if kind and (a.anomaly == "any" or kind == a.anomaly) and (i == 0 or rows[i - 1]["anomaly_type"] != kind):
				start = max(0, i - lead)
				break
		else:
			raise SystemExit(f"no anomaly of type {a.anomaly!r} in the data")

	state = {"FAN": False, "RELAY": False, "RGB": False}
	client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="hera-replay-board")

	def attributes() -> str:
		return json.dumps({"fan_state": state["FAN"], "relay_state": state["RELAY"], "rgb_state": state["RGB"]})

	def on_connect(c, u, f, rc, p=None):
		print("broker:", "connected" if rc == 0 else f"failed {rc}")
		c.subscribe("v1/devices/me/rpc/request/+")
		c.publish("v1/devices/me/attributes", attributes())

	def on_message(c, u, msg):
		try:
			body = json.loads(msg.payload)
		except json.JSONDecodeError:
			return
		method = str(body.get("method", ""))
		name = method[8:] if method.startswith(("setState", "getState")) else ""
		if name not in state:
			return
		if method.startswith("setState") and isinstance(body.get("params"), bool):
			state[name] = body["params"]
			c.publish("v1/devices/me/attributes", attributes())
		req_id = msg.topic.rsplit("/", 1)[-1]
		c.publish(f"v1/devices/me/rpc/response/{req_id}", "true" if state[name] else "false")
		print("rpc", method, body.get("params"), "->", state[name])

	client.on_connect, client.on_message = on_connect, on_message
	client.connect(a.host, a.port, keepalive=60)
	client.loop_start()
	print(f"replaying {path.name} from row {start} ({rows[start]['ts']}), speed x{a.speed:g}")
	try:
		i = start
		while True:
			r = rows[i % len(rows)]
			payload = {k: float(r[k]) for k in ("temperature", "humidity", "light")}
			client.publish("v1/devices/me/telemetry", json.dumps(payload))
			tag = f"  <- {r['anomaly_type']}" if r["anomaly_type"] else ""
			print(f"{r['ts'][11:19]} T={payload['temperature']:.2f} H={payload['humidity']:.2f} L={payload['light']:.0f}{tag}")
			i += 1
			time.sleep(INTERVAL_S / a.speed)
	except KeyboardInterrupt:
		pass
	finally:
		client.loop_stop()
		client.disconnect()
	return 0


if __name__ == "__main__":
	raise SystemExit(main())
