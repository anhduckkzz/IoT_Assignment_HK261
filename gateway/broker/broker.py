"""Broker MQTT local cho gateway (T08), chay tren PC.

Lay tu repo cu hera-aiot (backend/MQTT_Broker/mqtt_manager.py, phan amqtt Broker),
tach rieng thanh mot file chi chay broker.

Board ESP32, thiet bi mo phong, gateway CoreIOT, HEAR AI va dashboard deu noi
vao broker nay. Board dang nhap bang access token (username) nhu CoreIOT, broker
cho phep ket noi an danh nen token nao cung duoc chap nhan.

Chay:
  python gateway/broker/broker.py                 # 0.0.0.0:1883
  python gateway/broker/broker.py --port 1884
"""
import argparse
import asyncio
import logging
import os

from amqtt.broker import Broker


def build_config(host: str, port: int) -> dict:
    return {
        "listeners": {"default": {"type": "tcp", "bind": f"{host}:{port}"}},
        "plugins": {
            "amqtt.plugins.authentication.AnonymousAuthPlugin": {"allow_anonymous": True},
            "amqtt.plugins.sys.broker.BrokerSysPlugin": {"sys_interval": 10},
        },
    }


async def run(host: str, port: int):
    broker = Broker(build_config(host, port))
    await broker.start()
    print(f"MQTT broker dang chay tai {host}:{port} (Ctrl+C de dung)")
    try:
        await asyncio.Event().wait()
    finally:
        await broker.shutdown()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=os.getenv("MQTT_BROKER_BIND_HOST", "0.0.0.0"))
    ap.add_argument("--port", type=int, default=int(os.getenv("MQTT_PORT", "1883")))
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO if a.verbose else logging.WARNING)
    try:
        asyncio.run(run(a.host, a.port))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
