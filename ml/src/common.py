"""Shared definitions for the TinyML pipeline: sample window and feature computation.

The firmware (firmware/src/anomaly_detector.cpp) must compute features exactly like the functions here.
Sensors used: DHT20 (temperature, humidity) and the light sensor. There is no gas sensor.
"""
import numpy as np

WINDOW = 12            # 12 samples x 5 s = 1 minute
SAMPLE_PERIOD_S = 5
CLASSES = ["normal", "heat_fire", "sensor_fault"]
FEATURES = ["temp", "hum", "light", "d_temp", "std_temp", "std_hum"]


def window_features(temp, hum, light):
    """temp, hum, light: arrays of length WINDOW (oldest first, newest last). Returns the 6 features."""
    temp = np.asarray(temp, dtype=np.float32)
    hum = np.asarray(hum, dtype=np.float32)
    light = np.asarray(light, dtype=np.float32)
    return np.array([
        temp[-1], hum[-1], light[-1],
        temp[-1] - temp[0],
        temp.std(), hum.std(),
    ], dtype=np.float32)
