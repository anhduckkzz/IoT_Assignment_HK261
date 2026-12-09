"""HEAR gateway (T08): bridge between the MQTT broker on the PC and CoreIOT.

The board (or a simulator) connects to the local broker on the PC
(gateway/broker/broker.py, or Mosquitto) using the standard ThingsBoard topics.
This gateway logs in to CoreIOT with the access token of the device
IoT_Assignment_HEAR and forwards:

  Uplink (local -> CoreIOT):
    v1/devices/me/telemetry, v1/devices/me/attributes (client attributes)
    v1/devices/me/attributes/request/<id>   (board asks for shared attributes, OTA)
    v1/devices/me/rpc/response/<id>         (only for requests sent by CoreIOT)
    hear/ai/result (JSON, T09)              -> telemetry ai_status, ai_score, ...
  Downlink (CoreIOT -> local):
    v1/devices/me/rpc/request/<id>          (dashboard switches, RuleChain)
    v1/devices/me/attributes                (shared attributes: fw_*, thresholds)
    v1/devices/me/attributes/response/<id>

OTA (T14) through the gateway: when the board's server is the PC's IP address, the
firmware downloads from http://<PC>:8080/api/v1/<token>/firmware?... The gateway
listens on port 8080 and relays that request to https://app.coreiot.io
(--ota-port 0 disables it).

The token is read from COREIOT_TOKEN or coreiot/.env.

Run:
  python gateway/broker/broker.py
  python coreiot/coreiot_gateway.py --local-host 127.0.0.1 --local-port 1883
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import paho.mqtt.client as mqtt

from coreiot_device_sim import load_token  # reuse the token loader

TELEMETRY = "v1/devices/me/telemetry"
ATTRIBUTES = "v1/devices/me/attributes"
ATTR_REQ = "v1/devices/me/attributes/request/"
ATTR_RESP = "v1/devices/me/attributes/response/"
RPC_REQ = "v1/devices/me/rpc/request/"
RPC_RESP = "v1/devices/me/rpc/response/"
AI_TOPIC = "hear/ai/result"
ECHO_WINDOW_S = 5.0


def ai_to_telemetry(payload: bytes) -> str | None:
    """Convert an AI result into telemetry with an ai_ prefix for the dashboard."""
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    flat = {f"ai_{k}": v for k, v in data.items() if isinstance(v, (int, float, str, bool))}
    # ensure_ascii=False: Vietnamese text stays readable (UTF-8) in the log and on CoreIOT
    return json.dumps(flat, ensure_ascii=False) if flat else None


def show(payload) -> str:
    """Payload as readable text for the console log."""
    if isinstance(payload, bytes):
        payload = payload.decode("utf-8", errors="replace")
    return payload[:120]


class EchoGuard:
    """The local broker also delivers the gateway's own messages back to it
    (MQTT 3.1.1 has no no_local). Remember what was sent down so it is not
    forwarded back up to CoreIOT."""

    def __init__(self):
        self._sent: dict[str, float] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _key(topic: str, payload: bytes) -> str:
        return topic + "|" + hashlib.sha1(payload).hexdigest()

    def remember(self, topic: str, payload: bytes):
        with self._lock:
            now = time.monotonic()
            self._sent = {k: t for k, t in self._sent.items() if now - t < ECHO_WINDOW_S}
            self._sent[self._key(topic, payload)] = now

    def is_echo(self, topic: str, payload: bytes) -> bool:
        with self._lock:
            return self._sent.pop(self._key(topic, payload), None) is not None


def start_ota_proxy(port: int, cloud_host: str):
    """HTTP proxy: http://<PC>:<port>/api/v1/<token>/firmware -> https://<cloud_host>/..."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if not self.path.startswith("/api/v1/") or "/firmware" not in self.path:
                self.send_error(404)
                return
            url = f"https://{cloud_host}{self.path}"
            print("ota", "GET", self.path.split("?")[0].rsplit("/", 2)[-1], "->", cloud_host)
            try:
                with urllib.request.urlopen(url, timeout=30) as up:
                    self.send_response(up.status)
                    for name in ("Content-Type", "Content-Length", "Content-Disposition"):
                        if up.headers.get(name):
                            self.send_header(name, up.headers[name])
                    self.end_headers()
                    shutil.copyfileobj(up, self.wfile, 4096)
            except urllib.error.HTTPError as e:
                self.send_error(e.code, e.reason)
            except (urllib.error.URLError, OSError) as e:
                self.send_error(502, str(e))

        def log_message(self, fmt, *args):
            pass

    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"OTA proxy: http://0.0.0.0:{port}/api/v1/<token>/firmware -> https://{cloud_host}")
    return server


def main():
    # Windows consoles/pipes may default to cp1252; Vietnamese AI messages must not crash the log
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--local-host", default=os.getenv("LOCAL_MQTT_HOST", "127.0.0.1"))
    ap.add_argument("--local-port", type=int, default=int(os.getenv("LOCAL_MQTT_PORT", "1883")))
    ap.add_argument("--cloud-host", default=os.getenv("COREIOT_HOST", "app.coreiot.io"))
    ap.add_argument("--cloud-port", type=int, default=int(os.getenv("COREIOT_PORT", "1883")))
    ap.add_argument("--ota-port", type=int, default=int(os.getenv("OTA_PROXY_PORT", "8080")),
                    help="port of the OTA download proxy for the board, 0 = off")
    a = ap.parse_args()

    cloud = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="IoT_Assignment_HEAR_gateway")
    local = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="hear-coreiot-bridge")
    cloud.username_pw_set(load_token())
    echo = EchoGuard()
    cloud_rpc_ids: set[str] = set()  # answer CoreIOT only for RPCs it sent

    def down(topic: str, payload: bytes):
        echo.remember(topic, payload)
        local.publish(topic, payload)
        print("down", topic, show(payload))

    def on_cloud_connect(c, u, f, rc, p=None):
        print("CoreIOT:", "connected" if rc == 0 else f"failed {rc}")
        c.subscribe([(RPC_REQ + "+", 0), (ATTRIBUTES, 0), (ATTR_RESP + "+", 0)])

    def on_cloud_message(c, u, msg):
        # Commands from the dashboard/RuleChain and shared attributes -> down to the board
        if msg.topic.startswith(RPC_REQ):
            cloud_rpc_ids.add(msg.topic.rsplit("/", 1)[-1])
        down(msg.topic, msg.payload)

    def on_local_connect(c, u, f, rc, p=None):
        print("Local broker:", "connected" if rc == 0 else f"failed {rc}")
        c.subscribe([(TELEMETRY, 0), (ATTRIBUTES, 0), (ATTR_REQ + "+", 0),
                     (RPC_RESP + "+", 0), (AI_TOPIC, 0)])

    def on_local_message(c, u, msg):
        if echo.is_echo(msg.topic, msg.payload):
            return
        if msg.topic == AI_TOPIC:
            body = ai_to_telemetry(msg.payload)
            if body:
                cloud.publish(TELEMETRY, body, qos=1)
                print("up ai", show(body))
            return
        if msg.topic.startswith(RPC_RESP):
            req_id = msg.topic.rsplit("/", 1)[-1]
            if req_id not in cloud_rpc_ids:
                return  # RPC sent locally (HEAR AI / web dashboard): CoreIOT does not expect it
            cloud_rpc_ids.discard(req_id)
        cloud.publish(msg.topic, msg.payload, qos=1 if msg.topic == TELEMETRY else 0)
        print("up", msg.topic, show(msg.payload))

    cloud.on_connect, cloud.on_message = on_cloud_connect, on_cloud_message
    local.on_connect, local.on_message = on_local_connect, on_local_message
    cloud.reconnect_delay_set(1, 30)
    local.reconnect_delay_set(1, 30)
    ota = start_ota_proxy(a.ota_port, a.cloud_host) if a.ota_port else None
    cloud.connect(a.cloud_host, a.cloud_port, keepalive=60)
    local.connect(a.local_host, a.local_port, keepalive=60)
    cloud.loop_start()
    local.loop_start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        cloud.loop_stop()
        local.loop_stop()
        if ota:
            ota.shutdown()


if __name__ == "__main__":
    main()
