"""HERA - thiet bi mo phong cho CoreIOT (thay the board that khi chua co mach).

Gui telemetry (temperature, humidity, gas, light) va tra loi RPC cho 3 thiet bi
dau ra (FAN, RELAY, RGB), giong het giao thuc firmware ESP32 se dung.

Hai che do ket noi:
  --transport mqtt  (mac dinh) MQTT cong 1883, giong firmware va LAB1
  --transport http  HTTP device API, dung khi mang chan cong 1883

Token doc tu bien moi truong COREIOT_TOKEN hoac file .env (KHONG commit token).

Vi du:
  python coreiot/coreiot_device_sim.py
  python coreiot/coreiot_device_sim.py --transport http --gas-spike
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
        raise SystemExit("Thieu COREIOT_TOKEN (dat bien moi truong hoac tao coreiot/.env)")
    return tok


class SimDevice:
    """Trang thai cam bien va dau ra, dung chung cho ca hai transport."""

    def __init__(self, gas_spike: bool):
        self.state = {name: False for name in OUTPUTS}
        self.gas_spike = gas_spike
        self.t0 = time.time()

    def read_sensors(self) -> dict:
        gas = random.uniform(180, 420)
        if self.gas_spike and int(time.time() - self.t0) % 60 < 20:
            gas = random.uniform(700, 900)          # 20 s moi phut: gas cao de thu RuleChain
        if self.state["FAN"]:
            gas *= 0.8                              # quat bat thi gas giam nhe
        return {
            "temperature": round(random.uniform(27, 33), 1),
            "humidity": round(random.uniform(55, 80), 1),
            "gas": round(gas),
            "light": round(random.uniform(20, 90)),          # % (0..100), giống firmware
        }

    def state_attributes(self) -> dict:
        return {f"{k.lower()}_state": v for k, v in self.state.items()}

    def handle_rpc(self, method: str, params):
        """Tra ve (ket_qua, attributes_can_cap_nhat)."""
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

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="IoT_Assignment_HERA_sim")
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
    ap.add_argument("--gas-spike", action="store_true", help="tao gas cao 20 s moi phut")
    a = ap.parse_args()
    dev = SimDevice(a.gas_spike)
    (run_mqtt if a.transport == "mqtt" else run_http)(dev, load_token(), a.interval)
