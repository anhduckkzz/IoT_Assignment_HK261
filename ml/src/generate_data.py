"""Generate synthetic data for 3 classes: normal, heat_fire, sensor_fault.

Each episode has 96 samples (8 minutes, 5 s per sample). Outputs:
  data/raw_samples.csv : one row per sensor sample (episode, t, temperature, humidity, light, label)
  data/features.csv    : features per 1-minute window + label + episode
Light is in % (0..100).
"""
import argparse
import os
import numpy as np
import pandas as pd
from common import CLASSES, FEATURES, WINDOW, window_features

N = 96


def normal_episode(rng):
    t = np.arange(N)
    base_t = rng.uniform(22, 36)
    base_h = rng.uniform(35, 80)
    base_l = rng.uniform(2, 95)
    amp = rng.uniform(0, 1.5)
    per = rng.uniform(120, 360)
    temp = base_t + amp * np.sin(2 * np.pi * t / per + rng.uniform(0, 6.28)) + np.cumsum(rng.normal(0, 0.02, N))
    if rng.random() < 0.25:                      # air conditioner off: slow warm-up (hard negative)
        temp = temp + np.linspace(0, rng.uniform(0.5, 4), N)
    if rng.random() < 0.15:                      # hand or breath near the sensor: short bump (hard negative)
        s = int(rng.integers(10, N - 20))
        temp[s:s + 6] += rng.uniform(1, 4)
    hum = base_h - 1.5 * (temp - base_t) + rng.normal(0, 0.4, N)
    temp = temp + rng.normal(0, 0.1, N)
    light = np.full(N, base_l)
    for i in range(1, N):
        if rng.random() < 0.02:                  # lamp on/off: level jump
            light[i:] = np.clip(rng.uniform(0, 100), 0, 100)
    light = np.clip(light + rng.normal(0, 0.6, N), 0, 100)
    return temp, hum, light


def make_episode(cls, rng):
    temp, hum, light = normal_episode(rng)
    onset, delay = N, 4
    if cls == "normal":
        return temp, hum, light, onset, delay
    onset = int(rng.integers(26, 50))
    k = np.maximum(np.arange(N) - onset, 0)
    if cls == "heat_fire":
        rate = rng.uniform(0.12, 1.0)
        peak = rng.uniform(6, 30)
        dtemp = np.minimum(rate * k, peak)
        temp = temp + dtemp
        hum = np.clip(hum - rng.uniform(0.8, 2.0) * dtemp, 3, 100)
        if rng.random() < 0.4:                   # flame: light rises
            light = np.clip(light + rng.uniform(5, 30) * (1 - np.exp(-k / 10)), 0, 100)
    else:  # sensor_fault
        kind = rng.choice(["flat", "zero", "noisy"])
        s = slice(onset, N)
        if kind == "flat":
            temp[s] = temp[onset]
            hum[s] = hum[onset]
            delay = 11
        elif kind == "zero":
            temp[s] = 0.0
            hum[s] = 0.0
        else:
            m = N - onset
            temp[s] = temp[s] + rng.choice([-1, 1], m) * rng.uniform(5, 25, m)
            hum[s] = rng.uniform(0, 100, m)
    return temp, hum, light, onset, delay


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--episodes", type=int, default=1600)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="data")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    rng = np.random.default_rng(args.seed)

    probs = [0.5, 0.25, 0.25]
    raw_rows, feat_rows = [], []
    for ep in range(args.episodes):
        ci = int(rng.choice(len(CLASSES), p=probs))
        temp, hum, light, onset, delay = make_episode(CLASSES[ci], rng)
        for i in range(N):
            lab = CLASSES[ci] if (ci and i >= onset + delay) else "normal"
            raw_rows.append((ep, i, round(float(temp[i]), 3), round(float(hum[i]), 3),
                             round(float(light[i]), 3), lab))
            if i >= WINDOW - 1:
                f = window_features(temp[i - WINDOW + 1:i + 1], hum[i - WINDOW + 1:i + 1],
                                    light[i - WINDOW + 1:i + 1])
                feat_rows.append([ep, *[round(float(x), 5) for x in f], lab])

    pd.DataFrame(raw_rows, columns=["episode", "t", "temperature", "humidity", "light", "label"]) \
        .to_csv(f"{args.out}/raw_samples.csv", index=False)
    df = pd.DataFrame(feat_rows, columns=["episode", *FEATURES, "label"])
    df.to_csv(f"{args.out}/features.csv", index=False)
    print(df["label"].value_counts().to_string())
    print("episodes:", args.episodes, "windows:", len(df))


if __name__ == "__main__":
    main()
