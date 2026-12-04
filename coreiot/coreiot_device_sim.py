"""HEAR - simulated device for CoreIOT (stands in for the real board when no hardware is available).

Sends telemetry (temperature, humidity, light) and answers RPC for the 3 output
devices (FAN, RELAY, RGB), using the same protocol as the ESP32 firmware.

Two connection modes:
  --transport mqtt  (default) MQTT on port 1883, same as the firmware and LAB1
  --transport http  HTTP device API, for networks that block port 1883

The token is read from the COREIOT_TOKEN environment variable or the .env file (never commit the token).

Examples:
  python coreiot/coreiot_device_sim.py
  python coreiot/coreiot_device_sim.py --transport http --heat-spike
"""
import argparse
import json
import os
import random
import threading
import time
from pathlib import Path

HOST = os.getenv("COREIOT_HOST", "app.coreiot.io")
OUTPUTS = ("FAN", "RELAY", "RGB")


def load_token() -> str:
    tok = os.getenv("COREIOT_TOKEN")
    if not tok:
        env = Path(__file__).with_name(".env")
        if env.exists():
            for line in env.read_text(encoding="utf-8").splitlines():
                if line.startswith("COREIOT_TOKEN="):
                    tok = line.split("=", 1)[1].strip()
    if not tok:
        raise SystemExit("Missing COREIOT_TOKEN (set the environment variable or create coreiot/.env)")
    return tok


class SimDevice:
    """Sensor and output state, shared by both transports."""

    def __init__(self, heat_spike: bool):
        self.state = {name: False for name in OUTPUTS}
        self.heat_spike = heat_spike
        self.t0 = time.time()

    def read_sensors(self) -> dict:
        temp = random.uniform(27, 33)
        if self.heat_spike and int(time.time() - self.t0) % 60 < 20:
            temp = random.uniform(37, 40)           # 20 s every minute: high temperature to exercise the RuleChain
        if self.state["FAN"]:
            temp -= 2.0                             # temperature drops while the fan is on
        return {
            "temperature": round(temp, 1),
            "humidity": round(random.uniform(55, 80), 1),
            "light": round(random.uniform(20, 90)),          # % (0..100), same as the firmware
        }

    def state_attributes(self) -> dict:
        return {f"{k.lower()}_state": v for k, v in self.state.items()}

    def handle_rpc(self, method: str, params):
        """Return (result, attributes to update)."""
        if method.startswith("getState"):
            return self.state.get(method[len("getState"):]), None
        if method.startswith("setState"):
            name = method[len("setState"):]
            if name in self.state:
                self.state[name] = bool(params)
                return self.state[name], {f"{name.lower()}_state": self.state[name]}
        return None, None


def run_mqtt(dev: SimDevice, token: str, interval: float):
    import paho.mqtt.client as mqtt

    def on_connect(client, userdata, flags, rc, properties=None):
        print("MQTT connected" if rc == 0 else f"MQTT connect failed: {rc}")
        client.subscribe("v1/devices/me/rpc/request/+")
        client.publish("v1/devices/me/attributes", json.dumps(dev.state_attributes()))

    def on_message(client, userdata, msg):
        req_id = msg.topic.rsplit("/", 1)[-1]
        req = json.loads(msg.payload or b"{}")
        result, attrs = dev.handle_rpc(req.get("method", ""), req.get("params"))
        print("RPC", req, "->", result)
        if attrs:
            client.publish("v1/devices/me/attributes", json.dumps(attrs))
        client.publish(f"v1/devices/me/rpc/response/{req_id}", json.dumps(result))

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="IoT_Assignment_HEAR_sim")
    client.username_pw_set(token)
    client.on_connect, client.on_message = on_connect, on_message
    client.connect(HOST, 1883, keepalive=60)
    client.loop_start()
    try:
        while True:
            data = dev.read_sensors()
            client.publish("v1/devices/me/telemetry", json.dumps(data), qos=1)
            print("Sent", data)
            time.sleep(interval)
    finally:
        client.loop_stop()


def run_http(dev: SimDevice, token: str, interval: float):
    import requests

    base = f"https://{HOST}/api/v1/{token}"

    def rpc_loop():
        while True:
            try:
                r = requests.get(f"{base}/rpc", params={"timeout": 20000}, timeout=30)
                if r.status_code == 200 and r.text:
                    req = r.json()
                    result, attrs = dev.handle_rpc(req.get("method", ""), req.get("params"))
                    print("RPC", req, "->", result)
                    if attrs:
                        requests.post(f"{base}/attributes", json=attrs, timeout=10)
                    requests.post(f"{base}/rpc/{req['id']}", json=result, timeout=10)
            except requests.RequestException as e:
                print("RPC poll error:", e)
                time.sleep(2)

    requests.post(f"{base}/attributes", json=dev.state_attributes(), timeout=10)
    threading.Thread(target=rpc_loop, daemon=True).start()
    while True:
        data = dev.read_sensors()
        r = requests.post(f"{base}/telemetry", json=data, timeout=10)
        print("Sent", data, r.status_code)
        time.sleep(interval)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--transport", choices=["mqtt", "http"], default="mqtt")
    ap.add_argument("--interval", type=float, default=5.0)
    ap.add_argument("--heat-spike", action="store_true", help="raise temperature above 37 C for 20 s every minute")
    a = ap.parse_args()
    dev = SimDevice(a.heat_spike)
    (run_mqtt if a.transport == "mqtt" else run_http)(dev, load_token(), a.interval)
