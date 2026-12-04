"""Export real telemetry from CoreIOT to a CSV for retraining the T09 model.

CoreIOT keeps the board's telemetry history, so no local database is needed.
This script downloads temperature, humidity and light for a time range through
the CoreIOT REST API and writes the CSV format train_anomaly_model.py reads
(every row split=train, label=0: the data is assumed normal).

Environment (or coreiot/.env, never committed): COREIOT_HOST, COREIOT_USERNAME,
COREIOT_PASSWORD, COREIOT_DEVICE_NAME (default IoT_Assignment_HEAR).

Usage:
  python ai/ml/export_coreiot_telemetry.py --hours 24
  python ai/ml/train_anomaly_model.py --data ai/ml/data/coreiot_telemetry.csv
"""

from __future__ import annotations

import argparse
import csv
import os
import time
from datetime import UTC, datetime
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
KEYS = ("temperature", "humidity", "light")


def load_env() -> None:
	env = ROOT / "coreiot" / ".env"
	if env.exists():
		for line in env.read_text(encoding="utf-8").splitlines():
			if "=" in line and not line.lstrip().startswith("#"):
				key, value = line.split("=", 1)
				os.environ.setdefault(key.strip(), value.strip())


def main() -> int:
	load_env()
	ap = argparse.ArgumentParser()
	ap.add_argument("--hours", type=float, default=24)
	ap.add_argument("--out", default=str(ROOT / "ai" / "ml" / "data" / "coreiot_telemetry.csv"))
	a = ap.parse_args()

	host = os.getenv("COREIOT_HOST", "app.coreiot.io")
	user, password = os.getenv("COREIOT_USERNAME"), os.getenv("COREIOT_PASSWORD")
	if not user or not password:
		raise SystemExit("Set COREIOT_USERNAME and COREIOT_PASSWORD (environment or coreiot/.env)")
	base = f"https://{host}"
	r = requests.post(f"{base}/api/auth/login", json={"username": user, "password": password}, timeout=15)
	r.raise_for_status()
	headers = {"X-Authorization": f"Bearer {r.json()['token']}"}
	name = os.getenv("COREIOT_DEVICE_NAME", "IoT_Assignment_HEAR")
	r = requests.get(f"{base}/api/tenant/devices", params={"deviceName": name}, headers=headers, timeout=15)
	r.raise_for_status()
	device_id = r.json()["id"]["id"]

	end_ts = int(time.time() * 1000)
	start_ts = end_ts - int(a.hours * 3600 * 1000)
	r = requests.get(
		f"{base}/api/plugins/telemetry/DEVICE/{device_id}/values/timeseries",
		params={
			"keys": ",".join(KEYS),
			"startTs": start_ts,
			"endTs": end_ts,
			"limit": 500000,
			"agg": "NONE",
			"orderBy": "ASC",
		},
		headers=headers,
		timeout=60,
	)
	r.raise_for_status()
	data = r.json()

	# join the three series on timestamp (the board sends them in one message)
	rows: dict[int, dict] = {}
	for key in KEYS:
		for point in data.get(key, []):
			rows.setdefault(int(point["ts"]), {})[key] = point["value"]
	complete = [(ts, v) for ts, v in sorted(rows.items()) if all(k in v for k in KEYS)]

	out = Path(a.out)
	out.parent.mkdir(parents=True, exist_ok=True)
	with out.open("w", newline="", encoding="utf-8") as fh:
		w = csv.writer(fh)
		w.writerow(["ts", "split", *KEYS, "label", "anomaly_type"])
		for ts, v in complete:
			w.writerow([
				datetime.fromtimestamp(ts / 1000, tz=UTC).isoformat(), "train",
				v["temperature"], v["humidity"], v["light"], 0, "",
			])
	print(f"wrote {out}: {len(complete)} samples over {a.hours:g} h")
	return 0


if __name__ == "__main__":
	raise SystemExit(main())
