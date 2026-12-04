# Folder tree

```
IoT_Assignment_HK261/
├── README.md
├── .gitignore
├── .github/workflows/          # CI: strip AI co-author trailers from pushed commits
├── scripts/                    # strip-ai-trailers.sh (used by the workflow)
├── firmware/                   # Đức
│   ├── platformio.ini
│   ├── boards/
│   ├── include/
│   ├── src/
│   ├── tools/                  # build helper for the TensorFlow Lite library
│   └── data/                   # web page served by the ESP32
├── ml/                         # Đức: TinyML model that runs ON THE BOARD (T04, T05)
│   ├── src/                    # generate_data.py, train.py, common.py
│   ├── models/                 # anomaly_model.tflite and reports
│   └── tests/
├── coreiot/                    # Đức
│   ├── coreiot_device_sim.py
│   ├── coreiot_gateway.py      # T08 gateway (+ shared attributes, OTA proxy: added by Khánh Vy for An Lộc)
│   ├── .env.example
│   └── README.md
├── gateway/                    # An Lộc (done by Khánh Vy)
│   ├── broker/broker.py        # local MQTT broker (amqtt)
│   ├── requirements.txt
│   └── README.md               # gateway architecture, how to run
├── tools/                      # An Lộc (done by Khánh Vy)
│   └── latency/                # mqtt_rpc_latency.py, coreiot_latency.py
├── voice/                      # An Lộc (done by Khánh Vy), N02
│   └── voice_control.py
├── ai/                         # Khánh Vy (T09, N01): AI that runs ON THE GATEWAY (PC)
│   ├── HERA/                   # API on port 3002 (no database): assistant.py (one free LLM, 3 tools),
│   │   │                       # event detector, dashboard data, tests/
│   │   └── models/             # trained gateway model (anomaly_iforest.joblib)
│   ├── ml/                     # mock data, training/evaluation, CoreIOT export, replay for demo
│   ├── requirements.txt
│   └── .env.example
├── webapp/                     # Khánh Vy (T10, N06)
│   └── frontend/               # secondary React dashboard, data from the HERA API, no login
├── docs/
│   ├── folder-structure.md
│   ├── images/
│   └── report/
└── demo/
```

`ml/` (board, TensorFlow Lite) and `ai/ml/` (gateway, scikit-learn) are two separate models: the board model classifies each sample on the device, the gateway model looks at the stream of samples and publishes its result to CoreIOT through `hear/ai/result`.
