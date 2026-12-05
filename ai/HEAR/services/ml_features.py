"""Feature extraction shared by model training (ai/ml) and the gateway runtime.

One feature vector per telemetry sample (firmware interval 5 s), from the newest
sample, the previous samples of each sensor and the local time of day:

  value of each sensor            temperature, humidity, light (no gas sensor on the board)
  short delta  (1 min window)     jump against the last FEATURE_WINDOW samples
  short std    (1 min window)     log10(std + 0.001): a stuck sensor (std = 0) stands out,
                                  as do noisy/flickering readings
  long delta   (60 min window)    sustained change against the median of the last hour
                                  (median, so a past anomaly shorter than 30 min does not
                                  shift the baseline)
  hour of day  (sin, cos)         what is normal at noon (bright) is not normal at night
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone

SENSORS = ("temperature", "humidity", "light")
FEATURE_WINDOW = 12  # 1 min at 5 s
LONG_WINDOW = 720  # 60 min at 5 s
LOCAL_TZ = timezone(timedelta(hours=7))

FEATURE_NAMES = (
	*SENSORS,
	*(f"{s}_delta" for s in SENSORS),
	*(f"{s}_std" for s in SENSORS),
	*(f"{s}_long_delta" for s in SENSORS),
	"hour_sin",
	"hour_cos",
)


def _mean(values: Sequence[float]) -> float:
	return sum(values) / len(values)


def _median(values: Sequence[float]) -> float:
	ordered = sorted(values)
	mid = len(ordered) // 2
	return ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2


def _std(values: Sequence[float]) -> float:
	m = _mean(values)
	return math.sqrt(sum((v - m) ** 2 for v in values) / len(values))


def feature_vector(windows: dict[str, Sequence[float]], when: datetime) -> list[float] | None:
	"""windows[sensor] = recent values, newest last (up to LONG_WINDOW + 1 used).

	`when` is the sample time (any timezone; converted to local time UTC+7).
	Returns None until every sensor has at least FEATURE_WINDOW + 1 samples; the
	long window uses whatever history is available until it is full.
	"""
	values, deltas, stds, long_deltas = [], [], [], []
	for sensor in SENSORS:
		series = list(windows.get(sensor) or [])[-(LONG_WINDOW + 1) :]
		if len(series) < FEATURE_WINDOW + 1:
			return None
		current = series[-1]
		short = series[-(FEATURE_WINDOW + 1) :]
		values.append(current)
		deltas.append(current - _mean(short[:-1]))
		stds.append(math.log10(_std(short) + 0.001))
		long_deltas.append(current - _median(series[:-1]))
	local = when.astimezone(LOCAL_TZ) if when.tzinfo else when
	hour = local.hour + local.minute / 60 + local.second / 3600
	angle = 2 * math.pi * hour / 24
	return [*values, *deltas, *stds, *long_deltas, math.sin(angle), math.cos(angle)]
