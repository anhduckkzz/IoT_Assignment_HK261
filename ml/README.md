# ml: TinyML anomaly detection

Detects three conditions from a 1-minute window of the DHT20 and the light sensor on the Yolo UNO (ESP32-S3):
`normal`, `heat_fire`, `sensor_fault`. The project has no gas sensor.

```
ml/
├── src/
│   ├── common.py           window size, class list, 6 features (mirrored in firmware)
│   ├── generate_data.py    synthetic data generator (raw samples and window features)
│   └── train.py            train MLP 6-16-8-3, int8 quantization, export TFLite and C header
├── models/                 anomaly_model.tflite (deployed), anomaly_model.keras (float checkpoint),
│                           scaler.json (feature mean/std), results.json, class_report.txt
└── tests/check_features.cpp  checks the firmware feature code against src/common.py
```

## Run

```bash
cd ml
pip install -r requirements.txt
python src/generate_data.py      # data/raw_samples.csv, data/features.csv
python src/train.py              # models/ (tflite, keras checkpoint, scaler) and ../firmware/include/anomaly_model.h
```

## Pipeline

- Window: 12 samples x 5 s. Features: `temp, hum, light, d_temp, std_temp, std_hum`.
- Class indices (also `anomaly_class` in telemetry): 0 `normal`, 1 `heat_fire`, 2 `sensor_fault`.
- Split by episode (no window of the same episode in two sets).
- Model: MLP 6-16-8-3, int8 TFLite (3.5 KB), run with TensorFlow Lite Micro.
- `features.csv` also works with the data2model tool (input: 6 feature columns, label: `label`).
- Feature code in the firmware matches `common.py` (max difference 1e-5, see `tests/check_features.cpp`).

## Results (synthetic test split, 20 400 windows)

| Metric | MLP int8 (on device) | Fixed threshold (temperature >= 40 C) |
|---|---|---|
| Accuracy (3 classes) | 94.6% (float model 96.2%) | n/a |
| False alarm on normal windows | 2.7% | 0.1% |
| Recall `heat_fire` | 87.8% | 51.3% |
| Recall `sensor_fault` | 90.1% | 9.7% |
| Recall of all anomalies | 88.6% | 36.9% |

The model finds more than twice as many anomalies as a fixed threshold, at the cost of a higher false alarm rate.
These numbers come from synthetic data. Retrain with data logged from the real board before relying on them.
The earlier comparison with data2model models (9 features including gas) no longer applies and was removed.
