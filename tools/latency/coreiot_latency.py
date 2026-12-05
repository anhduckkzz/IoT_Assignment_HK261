"""Measure end-to-end latency through CoreIOT (chapter 4, measurement and testing).

Two metrics, each repeated --count times:

1. uplink  (device -> CoreIOT REST ingestion): publish telemetry {"latency_probe": n}
   with the device access token over MQTT, then poll the CoreIOT REST API until
   the value is stored. This does not measure rendered dashboard latency.
2. downlink (CoreIOT REST RPC -> device firmware ACK): call the same REST endpoint the
   dashboard switch uses, POST /api/plugins/rpc/twoway/{deviceId}
   {"method": "setStateRGB", "params": true}; the call returns when the device
   (board directly, or board behind coreiot_gateway.py) has answered.

For uplink the probe is sent by this script (it uses the device token), so run
it while the board or gateway is NOT connected with the same token, or use
--skip-uplink. Downlink needs the real board/gateway online.

Environment (or coreiot/.env): COREIOT_HOST, COREIOT_TOKEN, COREIOT_USERNAME,
COREIOT_PASSWORD, COREIOT_DEVICE_NAME (default IoT_Assignment_HEAR).

Example:
    python tools/latency/coreiot_latency.py --count 20
    python tools/latency/coreiot_latency.py --count 20 --skip-uplink --method setStateFAN
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import statistics
import time
import uuid
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import paho.mqtt.client as mqtt
import requests

ROOT = Path(__file__).resolve().parents[2]


def load_env() -> None:
	env = ROOT / "coreiot" / ".env"
	if env.exists():
		for line in env.read_text(encoding="utf-8").splitlines():
			if "=" in line and not line.lstrip().startswith("#"):
				key, value = line.split("=", 1)
				os.environ.setdefault(key.strip(), value.strip())


def summarize(values: list[float]) -> dict:
	if not values:
		return {"count": 0}
	ordered = sorted(values)
	return {
		"count": len(values),
		"mean_ms": round(statistics.mean(values), 1),
		"median_ms": round(statistics.median(values), 1),
		"p95_ms": round(ordered[min(len(ordered) - 1, round(0.95 * (len(ordered) - 1)))], 1),
		"min_ms": round(ordered[0], 1),
		"max_ms": round(ordered[-1], 1),
	}


class CoreIot:
	def __init__(self, host: str, username: str, password: str) -> None:
		self.base = f"https://{host}"
		r = requests.post(
			f"{self.base}/api/auth/login",
			json={"username": username, "password": password},
			timeout=15,
		)
		r.raise_for_status()
		self.headers = {"X-Authorization": f"Bearer {r.json()['token']}"}

	def device_id(self, name: str) -> str:
		r = requests.get(
			f"{self.base}/api/tenant/devices",
			params={"deviceName": name},
			headers=self.headers,
			timeout=15,
		)
		r.raise_for_status()
		return r.json()["id"]["id"]

	def latest(self, device_id: str, key: str):
		r = requests.get(
			f"{self.base}/api/plugins/telemetry/DEVICE/{device_id}/values/timeseries",
			params={"keys": key},
			headers=self.headers,
			timeout=15,
		)
		r.raise_for_status()
		values = r.json().get(key) or []
		return values[0]["value"] if values else None

	def rpc_twoway(self, device_id: str, method: str, params, timeout_ms: int):
		return requests.post(
			f"{self.base}/api/plugins/rpc/twoway/{device_id}",
			json={"method": method, "params": params, "timeout": timeout_ms},
			headers=self.headers,
			timeout=timeout_ms / 1000 + 5,
		)


def measure_uplink(api: CoreIot, device_id: str, host: str, token: str, count: int,
				   poll_s: float, timeout_s: float) -> list[dict]:
	client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"latency-probe-{uuid.uuid4().hex}")
	client.username_pw_set(token)
	client.connect(host, 1883, keepalive=30)
	client.loop_start()
	time.sleep(1.0)
	rows = []
	base = int(time.time())
	for i in range(count):
		probe = base * 1000 + i
		t0 = time.perf_counter()
		client.publish("v1/devices/me/telemetry", json.dumps({"latency_probe": probe}), qos=1)
		latency = None
		while time.perf_counter() - t0 < timeout_s:
			value = api.latest(device_id, "latency_probe")
			if value is not None and str(value).split(".")[0] == str(probe):
				latency = (time.perf_counter() - t0) * 1000
				break
			time.sleep(poll_s)
		rows.append({"metric": "uplink", "trial": i + 1, "latency_ms": latency and round(latency, 1)})
		print("uplink", i + 1, rows[-1]["latency_ms"])
		time.sleep(1.0)
	client.loop_stop()
	client.disconnect()
	return rows


def measure_downlink(api: CoreIot, device_id: str, method: str, count: int, timeout_ms: int) -> list[dict]:
	rows = []
	for i in range(count):
		params = i % 2 == 0
		t0 = time.perf_counter()
		r = api.rpc_twoway(device_id, method, params, timeout_ms)
		latency = (time.perf_counter() - t0) * 1000
		try:
			actual = r.json()
		except ValueError:
			actual = None
		ok = r.status_code == 200 and type(actual) is bool and actual is params
		rows.append({
			"metric": f"downlink {method}",
			"trial": i + 1,
			"latency_ms": round(latency, 1) if ok else None,
			"response": json.dumps(actual),
			"expected": params,
			"ok": ok,
		})
		print("downlink", i + 1, rows[-1]["latency_ms"], r.status_code)
		time.sleep(1.0)
	return rows


def main() -> int:
	load_env()
	ap = argparse.ArgumentParser()
	ap.add_argument("--count", type=int, default=20)
	ap.add_argument("--method", default="setStateRGB")
	ap.add_argument("--poll-ms", type=int, default=100)
	ap.add_argument("--timeout-ms", type=int, default=10000)
	ap.add_argument("--skip-uplink", action="store_true")
	ap.add_argument("--skip-downlink", action="store_true")
	ap.add_argument("--out-dir", default=str(Path(__file__).resolve().parent / "results"))
	a = ap.parse_args()

	host = os.getenv("COREIOT_HOST", "app.coreiot.io")
	user, password = os.getenv("COREIOT_USERNAME"), os.getenv("COREIOT_PASSWORD")
	if not user or not password:
		raise SystemExit("Set COREIOT_USERNAME and COREIOT_PASSWORD (environment or coreiot/.env)")
	if os.getenv("HEAR_CLOUD_WRITE_AUTHORIZED") != "yes":
		raise SystemExit("Require explicit device/scope authorization via HEAR_CLOUD_WRITE_AUTHORIZED=yes")
	api = CoreIot(host, user, password)
	device_id = api.device_id(os.getenv("COREIOT_DEVICE_NAME", "IoT_Assignment_HEAR"))

	rows: list[dict] = []
	if not a.skip_uplink:
		token = os.getenv("COREIOT_TOKEN")
		if not token:
			raise SystemExit("Set COREIOT_TOKEN for the uplink test, or pass --skip-uplink")
		rows += measure_uplink(api, device_id, host, token, a.count, a.poll_ms / 1000, a.timeout_ms / 1000)
	if not a.skip_downlink:
		rows += measure_downlink(api, device_id, a.method, a.count, a.timeout_ms)

	out = Path(a.out_dir) / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:12])
	out.mkdir(parents=True, exist_ok=False)
	with (out / "coreiot_latency.csv").open("w", newline="", encoding="utf-8") as fh:
		writer = csv.DictWriter(fh, fieldnames=["metric", "trial", "latency_ms", "response", "expected", "ok"])
		writer.writeheader()
		writer.writerows(rows)
	summary = {"_provenance": {"timestamp_utc": datetime.now(timezone.utc).isoformat(), "source_commit": subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip(), "metric_scope": "REST ingestion / server RPC RTT; not UI or physical actuation"}}
	for metric in sorted({r["metric"] for r in rows}):
		values = [r["latency_ms"] for r in rows if r["metric"] == metric and r["latency_ms"] is not None]
		summary[metric] = {**summarize(values), "failed": sum(1 for r in rows if r["metric"] == metric) - len(values)}
	(out / "coreiot_latency_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
	print(json.dumps(summary, indent=2))
	return 0 if rows and all(r["latency_ms"] is not None for r in rows) else 1


if __name__ == "__main__":
	raise SystemExit(main())
