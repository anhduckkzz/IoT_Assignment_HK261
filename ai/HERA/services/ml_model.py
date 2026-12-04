"""Trained anomaly model for the gateway AI (T09): build, save, load, score.

Two parts, both fitted only on normal telemetry (unsupervised):

* Isolation Forest (scikit-learn) on the scaled features: flags unusual
  combinations, e.g. light near 0 % at noon, humidity not following temperature.
* Robust z-score per feature (median and MAD learned from the data): flags values
  far outside what was seen, e.g. a stuck sensor (std = 0) or a big jump.
  Isolation Forest alone cannot rank values beyond the training range, so the two
  complement each other.

Each part is calibrated on the training data so that 0.5 = its `quantile`-th
percentile on normal samples (decision threshold) and 1.0 = twice as far. The
model score is the larger of the two. A flag is raised after `consecutive`
samples in a row score >= 0.5, which removes most single-sample false alarms.

Used by ai/ml/train_anomaly_model.py (training, evaluation) and by
services/event_detector.py (live scoring), so both use the same code.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from services.ml_features import FEATURE_NAMES, FEATURE_WINDOW, LONG_WINDOW

DEFAULT_MODEL_PATH = Path(__file__).resolve().parents[1] / "models" / "anomaly_iforest.joblib"
MAD_TO_SIGMA = 1.4826


def _calibrate(raw: np.ndarray, p50: float, p_thr: float) -> np.ndarray:
	return np.clip(0.5 * (raw - p50) / max(p_thr - p50, 1e-9), 0.0, 1.0)


class AnomalyModel:
	def __init__(self, bundle: dict[str, Any]) -> None:
		self.bundle = bundle
		self.pipeline = bundle["pipeline"]
		self.median = np.asarray(bundle["median"], dtype=float)
		self.mad = np.asarray(bundle["mad"], dtype=float)
		self.consecutive = int(bundle.get("consecutive", 2))
		self.feature_names = list(bundle["feature_names"])
		if self.feature_names != list(FEATURE_NAMES):
			raise ValueError("model features do not match services/ml_features.py; retrain the model")

	# ------------------------------------------------------------ training
	@classmethod
	def fit(
		cls,
		X: np.ndarray,
		*,
		quantile: float = 99.9,
		consecutive: int = 2,
		trees: int = 200,
		seed: int = 261,
		data_source: str = "",
	) -> AnomalyModel:
		import sklearn
		from sklearn.ensemble import IsolationForest
		from sklearn.pipeline import make_pipeline
		from sklearn.preprocessing import StandardScaler

		pipeline = make_pipeline(
			StandardScaler(),
			IsolationForest(n_estimators=trees, max_samples=256, random_state=seed, n_jobs=-1),
		)
		pipeline.fit(X)
		pipeline[-1].set_params(n_jobs=1)  # live scoring is one sample at a time

		median = np.median(X, axis=0)
		mad = np.median(np.abs(X - median), axis=0) * MAD_TO_SIGMA
		mad = np.where(mad < 1e-6, 1e-6, mad)

		if_raw = -pipeline.score_samples(X)
		z_raw = np.max(np.abs(X - median) / mad, axis=1)
		bundle = {
			"pipeline": pipeline,
			"median": median.tolist(),
			"mad": mad.tolist(),
			"if_p50": float(np.percentile(if_raw, 50)),
			"if_thr": float(np.percentile(if_raw, quantile)),
			"z_p50": float(np.percentile(z_raw, 50)),
			"z_thr": float(np.percentile(z_raw, quantile)),
			"quantile": quantile,
			"consecutive": consecutive,
			"feature_names": list(FEATURE_NAMES),
			"feature_window": FEATURE_WINDOW,
			"long_window": LONG_WINDOW,
			"sklearn_version": sklearn.__version__,
			"trained_at": datetime.now(UTC).isoformat(),
			"train_samples": int(len(X)),
			"data_source": data_source,
		}
		return cls(bundle)

	def save(self, path: Path = DEFAULT_MODEL_PATH) -> Path:
		import joblib

		path.parent.mkdir(parents=True, exist_ok=True)
		joblib.dump(self.bundle, path, compress=3)
		return path

	@classmethod
	def load(cls, path: Path = DEFAULT_MODEL_PATH) -> AnomalyModel:
		import joblib

		return cls(joblib.load(path))

	# ------------------------------------------------------------- scoring
	def score_matrix(self, X: np.ndarray) -> dict[str, np.ndarray]:
		X = np.asarray(X, dtype=float)
		if_score = _calibrate(-self.pipeline.score_samples(X), self.bundle["if_p50"], self.bundle["if_thr"])
		z_all = np.abs(X - self.median) / self.mad
		z_score = _calibrate(z_all.max(axis=1), self.bundle["z_p50"], self.bundle["z_thr"])
		return {
			"score": np.maximum(if_score, z_score),
			"if_score": if_score,
			"z_score": z_score,
			"top_feature": z_all.argmax(axis=1),
		}

	def score(self, features: Sequence[float]) -> dict[str, Any]:
		out = self.score_matrix(np.asarray(features, dtype=float).reshape(1, -1))
		top = int(out["top_feature"][0])
		return {
			"score": round(float(out["score"][0]), 3),
			"if_score": round(float(out["if_score"][0]), 3),
			"z_score": round(float(out["z_score"][0]), 3),
			"top_feature": self.feature_names[top],
		}

	def info(self) -> dict[str, Any]:
		b = self.bundle
		return {
			"name": "IsolationForest + robust z-score",
			"trained_at": b.get("trained_at"),
			"train_samples": b.get("train_samples"),
			"data_source": b.get("data_source"),
			"quantile": b.get("quantile"),
			"consecutive": self.consecutive,
		}
