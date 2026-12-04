"""Train and evaluate the T09 anomaly model (Isolation Forest) on telemetry.

Input : CSV with columns ts, split, temperature, humidity, light, label, anomaly_type
        (ai/ml/generate_mock_data.py, or real data exported with export_coreiot_telemetry.py
        where every row is split=train, label=0).
Output: ai/HERA/models/anomaly_iforest.joblib   model bundle loaded by the gateway
        ai/ml/results/metrics.json               evaluation numbers for the report

Model : ai/HERA/services/ml_model.py: Isolation Forest + robust z-score, trained
        only on normal data (unsupervised) on the 14 features of
        ai/HERA/services/ml_features.py; see that file for the calibration.

Baseline for comparison: the fixed threshold rules (temperature > 35 degC,
humidity < 30 % or > 80 %), i.e. what the gateway did before the model.

Usage:
  python ai/ml/train_anomaly_model.py
  python ai/ml/train_anomaly_model.py --data my.csv --quantile 99.0
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from collections import deque
from datetime import datetime
from pathlib import Path

import numpy as np
import sklearn
from sklearn.metrics import confusion_matrix, f1_score, precision_score, recall_score

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ai" / "HERA"))
from services.ml_features import (  # noqa: E402
	FEATURE_NAMES,
	FEATURE_WINDOW,
	LONG_WINDOW,
	SENSORS,
	feature_vector,
)
from services.ml_model import AnomalyModel  # noqa: E402

INTERVAL_S = 5
DEFAULT_DATA = ROOT / "ai" / "ml" / "data" / "mock_telemetry.csv"
DEFAULT_MODEL = ROOT / "ai" / "HERA" / "models" / "anomaly_iforest.joblib"
DEFAULT_RESULTS = ROOT / "ai" / "ml" / "results" / "metrics.json"


def load_rows(path: Path) -> list[dict]:
	with path.open(encoding="utf-8") as fh:
		return list(csv.DictReader(fh))


def build_features(rows: list[dict]) -> tuple[np.ndarray, list[dict]]:
	"""Feature matrix per split, in time order; rows without a full window are skipped."""
	X, meta = [], []
	windows = {s: deque(maxlen=LONG_WINDOW + 1) for s in SENSORS}
	split = None
	for row in rows:
		if row["split"] != split:  # new split: restart the windows
			split = row["split"]
			windows = {s: deque(maxlen=LONG_WINDOW + 1) for s in SENSORS}
		for s in SENSORS:
			windows[s].append(float(row[s]))
		vec = feature_vector(windows, datetime.fromisoformat(row["ts"]))
		if vec is None:
			continue
		X.append(vec)
		meta.append(row)
	return np.asarray(X, dtype=float), meta


def consecutive(flags: np.ndarray, k: int) -> np.ndarray:
	"""True where the last k flags (including this one) are all True."""
	if k <= 1:
		return flags
	out = np.zeros_like(flags)
	run = 0
	for i, f in enumerate(flags):
		run = run + 1 if f else 0
		out[i] = run >= k
	return out


def rule_flags(meta: list[dict]) -> np.ndarray:
	return np.array([
		float(r["temperature"]) > 35.0 or float(r["humidity"]) < 30.0 or float(r["humidity"]) > 80.0
		for r in meta
	])


def events_of(meta: list[dict]) -> list[dict]:
	events, current = [], None
	for i, r in enumerate(meta):
		kind = r.get("anomaly_type") or ""
		if kind and (current is None or current["type"] != kind or current["end"] != i):
			current = {"type": kind, "start": i, "end": i + 1}
			events.append(current)
		elif kind and current is not None:
			current["end"] = i + 1
		else:
			current = None
	return events


def event_report(events: list[dict], flags: np.ndarray) -> dict:
	per_type: dict[str, dict] = {}
	for e in events:
		hits = np.flatnonzero(flags[e["start"] : e["end"]])
		t = per_type.setdefault(e["type"], {"events": 0, "detected": 0, "delays_s": []})
		t["events"] += 1
		if hits.size:
			t["detected"] += 1
			t["delays_s"].append(int(hits[0]) * INTERVAL_S)
	out = {}
	for kind, t in sorted(per_type.items()):
		out[kind] = {
			"events": t["events"],
			"detected": t["detected"],
			"detection_rate": round(t["detected"] / t["events"], 3),
			"mean_delay_s": round(float(np.mean(t["delays_s"])), 1) if t["delays_s"] else None,
		}
	total = sum(v["events"] for v in out.values())
	found = sum(v["detected"] for v in out.values())
	return {"overall_detection_rate": round(found / total, 3) if total else None, "by_type": out}


ALERT_TAIL_SAMPLES = 24  # 2 min: the 1-min window still holds anomalous samples


def false_alarm_episodes(y: np.ndarray, flags: np.ndarray) -> tuple[int, int]:
	"""(episodes on normal data outside the alert tail, flagged samples inside the tail).

	An episode is a run of consecutive flagged normal samples. Samples within
	ALERT_TAIL_SAMPLES after an anomaly ends are the alert switching off late,
	not new false alarms, so they are counted separately.
	"""
	episodes, tail, since_anomaly, prev_flag = 0, 0, 10**9, False
	for label, flag in zip(y, flags, strict=True):
		since_anomaly = 0 if label == 1 else since_anomaly + 1
		is_fp = bool(flag) and label == 0
		if is_fp and since_anomaly <= ALERT_TAIL_SAMPLES:
			tail += 1
			is_fp = False
		if is_fp and not prev_flag:
			episodes += 1
		prev_flag = is_fp
	return episodes, tail


def sample_report(y: np.ndarray, flags: np.ndarray, hours_normal: float) -> dict:
	tn, fp, fn, tp = confusion_matrix(y, flags, labels=[0, 1]).ravel()
	episodes, tail = false_alarm_episodes(y, flags)
	return {
		"precision": round(float(precision_score(y, flags, zero_division=0)), 3),
		"recall": round(float(recall_score(y, flags, zero_division=0)), 3),
		"f1": round(float(f1_score(y, flags, zero_division=0)), 3),
		"confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
		"false_alarm_samples_per_hour": round(fp / hours_normal, 2) if hours_normal else None,
		"alert_tail_samples": tail,
		"false_alarm_episodes": episodes,
		"false_alarm_episodes_per_hour": round(episodes / hours_normal, 2) if hours_normal else None,
	}


def main() -> int:
	ap = argparse.ArgumentParser()
	ap.add_argument("--data", default=str(DEFAULT_DATA))
	ap.add_argument("--model-out", default=str(DEFAULT_MODEL))
	ap.add_argument("--results-out", default=str(DEFAULT_RESULTS))
	ap.add_argument("--quantile", type=float, default=99.9, help="percentile of normal scores used as threshold")
	ap.add_argument("--consecutive", type=int, default=2, help="flags in a row needed to raise an event")
	ap.add_argument("--trees", type=int, default=200)
	ap.add_argument("--seed", type=int, default=261)
	a = ap.parse_args()

	data_path = Path(a.data)
	if not data_path.exists():
		raise SystemExit(f"{data_path} not found. Run: python ai/ml/generate_mock_data.py")
	rows = load_rows(data_path)
	train_rows = [r for r in rows if r["split"] == "train"]
	test_rows = [r for r in rows if r["split"] == "test"]
	X_train, _ = build_features(train_rows)
	print(f"train: {len(X_train)} samples, {len(FEATURE_NAMES)} features")

	t0 = time.perf_counter()
	model = AnomalyModel.fit(
		X_train,
		quantile=a.quantile,
		consecutive=a.consecutive,
		trees=a.trees,
		seed=a.seed,
		data_source=data_path.name,
	)
	train_seconds = time.perf_counter() - t0
	model_out = model.save(Path(a.model_out))

	results: dict = {
		"model": "StandardScaler + IsolationForest, plus robust z-score (median/MAD); score = max",
		"n_estimators": a.trees,
		"threshold_quantile": a.quantile,
		"features": list(FEATURE_NAMES),
		"feature_window_samples": FEATURE_WINDOW,
		"long_window_samples": LONG_WINDOW,
		"consecutive_flags": a.consecutive,
		"data": data_path.name,
		"train_samples": len(X_train),
		"train_seconds": round(train_seconds, 2),
		"model_file": (
			model_out.resolve().relative_to(ROOT).as_posix()
			if model_out.resolve().is_relative_to(ROOT)
			else str(model_out)
		),
		"model_size_kb": round(model_out.stat().st_size / 1024, 1),
		"sklearn_version": sklearn.__version__,
	}

	if test_rows:
		X_test, meta = build_features(test_rows)
		y = np.array([int(r["label"]) for r in meta])
		t0 = time.perf_counter()
		parts = model.score_matrix(X_test)
		infer_ms = (time.perf_counter() - t0) * 1000 / len(X_test)
		# single-sample latency, as the gateway scores one sample at a time
		t0 = time.perf_counter()
		for vec in X_test[:200]:
			model.score(vec)
		single_ms = (time.perf_counter() - t0) * 1000 / 200

		ml = consecutive(parts["score"] >= 0.5, a.consecutive)
		if_only = consecutive(parts["if_score"] >= 0.5, a.consecutive)
		z_only = consecutive(parts["z_score"] >= 0.5, a.consecutive)
		rules = rule_flags(meta)
		combined = ml | rules
		hours_normal = float((y == 0).sum()) * INTERVAL_S / 3600
		events = events_of(meta)
		results.update({
			"test_samples": len(X_test),
			"test_anomalous_samples": int(y.sum()),
			"test_events": len(events),
			"inference_ms_per_sample_batch": round(infer_ms, 4),
			"inference_ms_single_sample": round(single_ms, 3),
			"sample_level": {
				"rules_only": sample_report(y, rules, hours_normal),
				"isolation_forest_only": sample_report(y, if_only, hours_normal),
				"robust_z_only": sample_report(y, z_only, hours_normal),
				"ml_only": sample_report(y, ml, hours_normal),
				"rules_or_ml": sample_report(y, combined, hours_normal),
			},
			"event_level": {
				"rules_only": event_report(events, rules),
				"isolation_forest_only": event_report(events, if_only),
				"robust_z_only": event_report(events, z_only),
				"ml_only": event_report(events, ml),
				"rules_or_ml": event_report(events, combined),
			},
		})

	results_out = Path(a.results_out)
	results_out.parent.mkdir(parents=True, exist_ok=True)
	results_out.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
	print(json.dumps({k: v for k, v in results.items() if k in ("model_size_kb", "inference_ms_single_sample")}, indent=2))
	for name, rep in results.get("sample_level", {}).items():
		print(f"{name:22s} precision {rep['precision']:.3f} recall {rep['recall']:.3f} f1 {rep['f1']:.3f} "
			  f"false-alarm episodes/h {rep['false_alarm_episodes_per_hour']}")
	if "event_level" in results:
		for name, rep in results["event_level"].items():
			print(name, "events detected:", rep["overall_detection_rate"],
				  {k: v["detection_rate"] for k, v in rep["by_type"].items()})
	print("model ->", model_out)
	return 0


if __name__ == "__main__":
	raise SystemExit(main())
