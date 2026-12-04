# Folder tree

```
IoT_Assignment_HK261/
├── README.md
├── .gitignore
├── firmware/                   # Đức
│   ├── platformio.ini
│   ├── boards/
│   ├── include/
│   ├── src/
│   ├── tools/                  # build helper for the TensorFlow Lite library
│   └── data/                   # web page served by the ESP32
├── ml/                         # Đức
│   ├── src/                    # generate_data.py, train.py, common.py
│   ├── models/                 # anomaly_model.tflite and reports
│   └── tests/
├── coreiot/                    # Đức
│   ├── coreiot_device_sim.py
│   ├── .env.example
│   └── README.md
├── gateway/                    # An Lộc
│   ├── coreiot_gateway.py
│   └── broker/
├── tools/                      # An Lộc
│   └── latency/
├── voice/                      # An Lộc
├── ai/                         # Khánh Vy
├── webapp/                     # Khánh Vy
│   ├── frontend/
│   └── backend/
├── docs/
│   ├── folder-structure.md
│   ├── report/
│   ├── images/
│   └── references.md
└── demo/
```
