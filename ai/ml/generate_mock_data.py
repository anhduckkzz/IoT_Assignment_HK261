"""Generate labelled mock telemetry for training the T09 anomaly model.

Why mock data: the project uses no database, and the old MongoDB data from
hera-aiot is simulator output on other scales (gas around 145, humidity up to
105 %), so it does not match the new firmware. This script produces data in the
firmware's units at its 5 s interval:

  temperature, humidity (DHT20: degC, %), light (% 0..100)
  (the board has no gas sensor: MQ2 was removed from the project)

Normal behaviour (train + test):
  - day/night cycle of temperature and light, humidity moving opposite to temperature
  - slow random drift, sensor noise
  - room lamp on in the evening (step in light)
  - cooking at lunch and dinner (temperature +0.8..1.5 degC, humidity +4..8 % for ~30 min)

Labelled anomalies (test split only):
  overheat        temperature climbs past 35 degC over ~10 min (heater, fire)
  temp_spike      temperature +4..7 degC within ~1 min (often still below 35 degC)
  humidity_drop   humidity -15..-25 % suddenly (often still above 30 %)
  sensor_stuck    DHT20 freezes: temperature and humidity constant for 10..20 min
  light_flicker   light jumps between dark and bright every few samples
  light_dropout   light reads ~0 % during the day (sensor unplugged / broken)

Usage:
  python ai/ml/generate_mock_data.py                # writes ai/ml/data/mock_telemetry.csv
  python ai/ml/generate_mock_data.py --train-days 4 --test-days 2 --seed 7
"""

from __future__ import annotations

import argparse
import csv
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

INTERVAL_S = 5
SAMPLES_PER_DAY = 24 * 3600 // INTERVAL_S
ANOMALY_TYPES = (
	"overheat",
	"temp_spike",
	"humidity_drop",
	"sensor_stuck",
	"light_flicker",
	"light_dropout",
)


def normal_day_series(rng: np.random.Generator, n: int, start_offset: int) -> dict[str, np.ndarray]:
	t = (np.arange(n) + start_offset) * INTERVAL_S
	hour = (t / 3600.0) % 24
	day_index = (t // 86400).astype(int)
	day_offset = rng.normal(0, 0.8, size=day_index.max() + 1)[day_index]

	def walk(scale: float, limit: float) -> np.ndarray:
		steps = rng.normal(0, scale, size=n)
		out = np.empty(n)
		acc = 0.0
		for i, s in enumerate(steps):
			acc = max(-limit, min(limit, acc * 0.999 + s))
			out[i] = acc
		return out

	temperature = (
		28.0 + 3.0 * np.sin(2 * np.pi * (hour - 9) / 24) + day_offset
		+ walk(0.01, 1.0) + rng.normal(0, 0.12, n)
	)
	humidity = (
		68.0 - 2.2 * (temperature - 28.0) + walk(0.03, 3.0) + rng.normal(0, 0.6, n)
	)

	daylight = np.where(
		(hour >= 6) & (hour < 18),
		25 + 60 * np.sin(np.pi * np.clip(hour - 6, 0, 12) / 12),
		4.0,
	)
	clouds = walk(0.15, 10.0)
	lamp = np.where((hour >= 18.5) & (hour < 23.0), 22.0, 0.0)
	light = daylight + np.where((hour >= 6) & (hour < 18), clouds, 0) + lamp + rng.normal(0, 1.5, n)

	for start_h, length_min in ((11.5, 30), (18.0, 40)):
		# cooking: warmer and more humid for a while, amplitude differs per day
		amp = rng.uniform(0.8, 1.5, size=day_index.max() + 1)[day_index]
		phase = (hour - start_h) * 60 / length_min
		bump = np.where((phase >= 0) & (phase <= 1), np.sin(np.pi * np.clip(phase, 0, 1)), 0.0)
		temperature = temperature + amp * bump
		humidity = humidity + 5.0 * amp * bump

	return {
		"temperature": temperature,
		"humidity": np.clip(humidity, 35, 90),
		"light": np.clip(light, 0, 100),
	}


def inject_anomalies(
	rng: np.random.Generator, series: dict[str, np.ndarray], events_per_type: int
) -> tuple[np.ndarray, np.ndarray, list[dict]]:
	n = len(series["temperature"])
	label = np.zeros(n, dtype=int)
	kind = np.array([""] * n, dtype=object)
	events: list[dict] = []
	busy = np.zeros(n, dtype=bool)

	def free_slot(length: int) -> int:
		for _ in range(1000):
			start = int(rng.integers(200, n - length - 200))
			if not busy[start - 120 : start + length + 120].any():
				return start
		raise RuntimeError("no free slot for anomaly; increase test days")

	for anomaly in ANOMALY_TYPES:
		for _ in range(events_per_type):
			if anomaly == "overheat":
				ramp, hold = int(rng.integers(96, 144)), int(rng.integers(36, 72))
				length = ramp + hold + 36
				s = free_slot(length)
				peak = rng.uniform(36.5, 42.0)
				base = series["temperature"][s]
				shape = np.concatenate([
					np.linspace(0, 1, ramp), np.ones(hold), np.linspace(1, 0, 36)
				])
				series["temperature"][s : s + length] += (peak - base) * shape
				series["humidity"][s : s + length] -= 0.8 * (peak - base) * shape
			elif anomaly == "temp_spike":
				rise, hold = int(rng.integers(6, 15)), int(rng.integers(48, 72))
				length = rise + hold + 12
				s = free_slot(length)
				amp = rng.uniform(4, 7)
				shape = np.concatenate([np.linspace(0, 1, rise), np.ones(hold), np.linspace(1, 0, 12)])
				series["temperature"][s : s + length] += amp * shape
				series["humidity"][s : s + length] -= 1.5 * amp * shape
			elif anomaly == "humidity_drop":
				length = int(rng.integers(60, 120))
				s = free_slot(length)
				series["humidity"][s : s + length] -= rng.uniform(15, 25)
			elif anomaly == "sensor_stuck":
				length = int(rng.integers(120, 240))
				s = free_slot(length)
				series["temperature"][s : s + length] = round(float(series["temperature"][s]), 2)
				series["humidity"][s : s + length] = round(float(series["humidity"][s]), 2)
			elif anomaly == "light_flicker":
				length = int(rng.integers(18, 36))
				s = free_slot(length)
				pattern = np.where((np.arange(length) // 2) % 2 == 0, 5.0, 90.0)
				series["light"][s : s + length] = pattern + rng.normal(0, 2, length)
			elif anomaly == "light_dropout":
				length = int(rng.integers(60, 120))
				day_samples = np.where(
					((np.arange(n) * INTERVAL_S / 3600.0) % 24 >= 8)
					& ((np.arange(n) * INTERVAL_S / 3600.0) % 24 < 16)
				)[0]
				for _ in range(1000):
					s = int(rng.choice(day_samples))
					if s + length < n - 200 and not busy[s - 120 : s + length + 120].any():
						break
				series["light"][s : s + length] = np.abs(rng.normal(0, 0.4, length))
			label[s : s + length] = 1
			kind[s : s + length] = anomaly
			busy[s : s + length] = True
			events.append({"type": anomaly, "start": s, "end": s + length})

	series["humidity"] = np.clip(series["humidity"], 5, 100)
	series["light"] = np.clip(series["light"], 0, 100)
	return label, kind, events


def main() -> None:
	ap = argparse.ArgumentParser()
	ap.add_argument("--train-days", type=float, default=3)
	ap.add_argument("--test-days", type=float, default=2)
	ap.add_argument("--events-per-type", type=int, default=8)
	ap.add_argument("--seed", type=int, default=261)
	ap.add_argument("--out", default=str(Path(__file__).resolve().parent / "data" / "mock_telemetry.csv"))
	a = ap.parse_args()

	rng = np.random.default_rng(a.seed)
	n_train = int(a.train_days * SAMPLES_PER_DAY)
	n_test = int(a.test_days * SAMPLES_PER_DAY)
	train = normal_day_series(rng, n_train, 0)
	test = normal_day_series(rng, n_test, n_train)
	label, kind, events = inject_anomalies(rng, test, a.events_per_type)

	start = datetime(2026, 11, 1, tzinfo=UTC) - timedelta(hours=7)  # local midnight (UTC+7)
	out = Path(a.out)
	out.parent.mkdir(parents=True, exist_ok=True)
	with out.open("w", newline="", encoding="utf-8") as fh:
		w = csv.writer(fh)
		w.writerow(["ts", "split", "temperature", "humidity", "light", "label", "anomaly_type"])
		for split, data, offset in (("train", train, 0), ("test", test, n_train)):
			n = len(data["temperature"])
			for i in range(n):
				ts = start + timedelta(seconds=(offset + i) * INTERVAL_S)
				is_test = split == "test"
				w.writerow([
					ts.isoformat(), split,
					f"{data['temperature'][i]:.2f}", f"{data['humidity'][i]:.2f}",
					f"{data['light'][i]:.0f}",
					int(label[i]) if is_test else 0, kind[i] if is_test else "",
				])
	print(f"wrote {out} : train {n_train} rows, test {n_test} rows, {len(events)} anomaly events")
	for t in ANOMALY_TYPES:
		print(f"  {t}: {sum(1 for e in events if e['type'] == t)} events")
	if math.isnan(float(train["temperature"].mean())):
		raise SystemExit("bad data")


if __name__ == "__main__":
	main()
