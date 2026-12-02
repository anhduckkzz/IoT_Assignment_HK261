"""HERA gateway (T08): cau noi giua broker MQTT tren may tinh va CoreIOT.

Firmware ESP32 dang noi vao broker local (backend/MQTT_Broker/mqtt_manager.py)
bang cac topic chuan ThingsBoard. Gateway nay:
  - Len (uplink):   local v1/devices/me/telemetry, attributes      -> CoreIOT
  - Xuong (downlink): CoreIOT v1/devices/me/rpc/request/<id>       -> local
  - Phan hoi:       local v1/devices/me/rpc/response/<id>          -> CoreIOT
  - Ket qua AI (T09): local hera/ai/result (JSON)                  -> CoreIOT telemetry ai_*

Nho vay backend AI van doc du lieu tai cho, con CoreIOT co du lieu de ve
dashboard, chay RuleChain va alarm. Token doc tu COREIOT_TOKEN hoac coreiot/.env.

Chay:
  python coreiot/coreiot_gateway.py --local-host 127.0.0.1 --local-port 1883
"""
import argparse
import json
import os
import time

import paho.mqtt.client as mqtt

from coreiot_device_sim import load_token  # dung chung cach doc token

TELEMETRY = "v1/devices/me/telemetry"
ATTRIBUTES = "v1/devices/me/attributes"
RPC_REQ = "v1/devices/me/rpc/request/"
RPC_RESP = "v1/devices/me/rpc/response/"
AI_TOPIC = "hera/ai/result"


def ai_to_telemetry(payload: bytes) -> str | None:
    """Doi ket qua AI thanh telemetry co tien to ai_ de ve tren dashboard."""
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    flat = {f"ai_{k}": v for k, v in data.items() if isinstance(v, (int, float, str, bool))}
    return json.dumps(flat) if flat else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--local-host", default=os.getenv("LOCAL_MQTT_HOST", "127.0.0.1"))
    ap.add_argument("--local-port", type=int, default=int(os.getenv("LOCAL_MQTT_PORT", "1883")))
    ap.add_argument("--cloud-host", default=os.getenv("COREIOT_HOST", "app.coreiot.io"))
    ap.add_argument("--cloud-port", type=int, default=int(os.getenv("COREIOT_PORT", "1883")))
    a = ap.parse_args()

    cloud = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="IoT_Assignment_HERA_gateway")
    local = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="hera-coreiot-bridge")
    cloud.username_pw_set(load_token())

    def on_cloud_connect(c, u, f, rc, p=None):
        print("CoreIOT:", "connected" if rc == 0 else f"failed {rc}")
        c.subscribe(RPC_REQ + "+")

    def on_cloud_message(c, u, msg):
        # Lenh tu dashboard hoac RuleChain -> chuyen xuong firmware qua broker local
        print("down", msg.topic, msg.payload[:120])
        local.publish(msg.topic, msg.payload)

    def on_local_connect(c, u, f, rc, p=None):
        print("Local broker:", "connected" if rc == 0 else f"failed {rc}")
        c.subscribe([(TELEMETRY, 0), (ATTRIBUTES, 0), (RPC_RESP + "+", 0), (AI_TOPIC, 0)])

    def on_local_message(c, u, msg):
        if msg.topic == AI_TOPIC:
            body = ai_to_telemetry(msg.payload)
            if body:
                cloud.publish(TELEMETRY, body, qos=1)
            return
        cloud.publish(msg.topic, msg.payload, qos=1 if msg.topic == TELEMETRY else 0)
        print("up", msg.topic, msg.payload[:120])

    cloud.on_connect, cloud.on_message = on_cloud_connect, on_cloud_message
    local.on_connect, local.on_message = on_local_connect, on_local_message
    cloud.reconnect_delay_set(1, 30)
    local.reconnect_delay_set(1, 30)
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


if __name__ == "__main__":
    main()
