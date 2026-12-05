"""Measure ESP32 MQTT RPC round-trip latency on the local broker (gateway side).

Taken from hera-aiot/evaluation/firmware_mqtt_rpc_latency.py and adapted to the
new firmware RPC: setStateFAN / setStateRELAY / setStateRGB with a boolean
param; the board answers "true"/"false" on v1/devices/me/rpc/response/<id>.

Example (board or simulator connected to the PC broker):
    python tools/latency/mqtt_rpc_latency.py --broker 127.0.0.1 --count 50 --method setStateRGB
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import threading
import time
import uuid
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import paho.mqtt.client as mqtt


def percentile(values: list[float], pct: float) -> float | None:
	if not values:
		return None
	ordered = sorted(values)
	index = min(len(ordered) - 1, max(0, round((pct / 100) * (len(ordered) - 1))))
	return ordered[index]


def response_matches(expected, actual):
	return type(expected) is type(actual) and expected == actual


def main() -> int:
	parser = argparse.ArgumentParser()
	parser.add_argument("--broker", default="127.0.0.1")
	parser.add_argument("--port", type=int, default=1883)
	parser.add_argument("--count", type=int, default=100)
	parser.add_argument("--interval-ms", type=int, default=250)
	parser.add_argument("--timeout-ms", type=int, default=3000)
	parser.add_argument("--method", choices=["setStateRGB", "setStateRELAY", "setStateFAN"], default="setStateRGB")
	parser.add_argument("--params", default="true", help="JSON value, e.g. true or false")
	parser.add_argument("--toggle", action="store_true", help="alternate true/false each request")
	parser.add_argument("--request-prefix", default="v1/devices/me/rpc/request")
	parser.add_argument("--response-prefix", default="v1/devices/me/rpc/response")
	parser.add_argument("--out-dir", default=str(Path(__file__).resolve().parent / "results"))
	parser.add_argument("--scope", choices=["SIM", "PHYSICAL"], required=True)
	args = parser.parse_args()
	if args.count <= 0 or args.timeout_ms <= 0 or args.interval_ms < 0:
		parser.error("count/timeout must be positive and interval nonnegative")

	try:
		params = json.loads(args.params)
	except json.JSONDecodeError as exc:
		raise SystemExit(f"--params must be valid JSON: {exc}") from exc

	run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:12]
	if type(params) is not bool:
		parser.error("on/off RPC params must be JSON true or false")
	out_dir = Path(args.out_dir) / run_id
	out_dir.mkdir(parents=True, exist_ok=False)
	csv_path = out_dir / "firmware_rpc_latency.csv"
	summary_path = out_dir / "firmware_rpc_latency_summary.json"

	pending: dict[str, dict] = {}
	sent_at = {}
	rows: list[dict] = []
	lock = threading.Lock()
	connected = threading.Event()

	def on_connect(client, _userdata, _flags, rc):
		if rc != 0:
			raise RuntimeError(f"MQTT connect failed with rc={rc}")
		client.subscribe(f"{args.response_prefix}/+")
		# Readiness is set only after SUBACK.

	def on_message(_client, _userdata, msg):
		request_id = msg.topic.rsplit("/", 1)[-1]
		now = time.perf_counter_ns()
		with lock:
			item = pending.pop(request_id, None)
		if item is None:
			return
		latency_ms = (now - item["sent_ns"]) / 1_000_000
		try:
			response = json.loads(msg.payload.decode("utf-8"))
		except Exception:
			response = {"raw": msg.payload.decode("utf-8", errors="replace")}
		ok = response_matches(item["params"], response) and latency_ms <= args.timeout_ms
		rows.append(
			{
				"request_id": request_id,
				"method": item["method"],
				"params": json.dumps(item["params"]),
				"latency_ms": round(latency_ms, 3),
				"ok": ok,
				"response": json.dumps(response, ensure_ascii=False),
			}
		)

	client = mqtt.Client(
		mqtt.CallbackAPIVersion.VERSION1, client_id=f"hera-rpc-latency-{uuid.uuid4().hex}"
	)
	client.on_subscribe = lambda *unused: connected.set()
	client.on_connect = on_connect
	client.on_message = on_message
	client.connect(args.broker, args.port, keepalive=30)
	client.loop_start()
	if not connected.wait(5):
		raise SystemExit("Timed out waiting for MQTT connection")

	for index in range(args.count):
		request_id = run_id + "-" + str(index)  # numeric id, like CoreIOT
		if isinstance(params, bool) and args.toggle:
			params = index % 2 == 0
		sent_at[request_id] = datetime.now(timezone.utc).isoformat()
		payload = {"method": args.method, "params": params}
		with lock:
			pending[request_id] = {
				"sent_ns": time.perf_counter_ns(),
				"method": args.method,
				"params": params,
			}
		info = client.publish(f"{args.request_prefix}/{request_id}", json.dumps(payload))
		if info.rc != mqtt.MQTT_ERR_SUCCESS:
			with lock:
				pending.pop(request_id, None)
			rows.append({"request_id": request_id, "method": args.method, "params": json.dumps(params), "latency_ms": "", "ok": False, "response": "publish_failed"})
		time.sleep(args.interval_ms / 1000)

	deadline = time.time() + (args.timeout_ms / 1000)
	while time.time() < deadline:
		with lock:
			if not pending:
				break
		time.sleep(0.05)

	with lock:
		for request_id, item in pending.items():
			rows.append(
				{
					"request_id": request_id,
					"method": item["method"],
					"params": json.dumps(item["params"]),
					"latency_ms": "",
					"ok": False,
					"response": "timeout",
				}
			)

	client.loop_stop()
	client.disconnect()

	for row in rows:
		row["sent_at_utc"] = sent_at[row["request_id"]]
	with csv_path.open("x", newline="", encoding="utf-8") as fh:
		writer = csv.DictWriter(
			fh,
			fieldnames=["request_id", "method", "params", "latency_ms", "ok", "response", "sent_at_utc"],
		)
		writer.writeheader()
		writer.writerows(rows)

	latencies = [float(row["latency_ms"]) for row in rows if row["latency_ms"] != ""]
	ok_count = sum(1 for row in rows if row["ok"] is True)
	summary = {
		"run_id": run_id,
		"scope": args.scope,
		"source_commit": subprocess.check_output(["git", "-C", str(Path(__file__).resolve().parents[2]), "rev-parse", "HEAD"], text=True).strip(),
		"metric": "MQTT RPC RTT; not UI or physical actuation latency",
		"timestamp_utc": datetime.now(timezone.utc).isoformat(),
		"total": len(rows),
		"successful": ok_count,
		"success_rate_percent": round(ok_count / len(rows) * 100, 2) if rows else 0,
		"timeout_count": sum(1 for row in rows if row["response"] == "timeout"),
		"latency_ms": {
			"mean": round(statistics.mean(latencies), 3) if latencies else None,
			"median": round(statistics.median(latencies), 3) if latencies else None,
			"p95": round(percentile(latencies, 95), 3) if latencies else None,
			"min": round(min(latencies), 3) if latencies else None,
			"max": round(max(latencies), 3) if latencies else None,
		},
	}
	summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
	print(json.dumps(summary, indent=2))
	return 0 if ok_count == args.count else 1


if __name__ == "__main__":
	raise SystemExit(main())

