# Cây thư mục

```
IoT_Assignment_HK261/
├── README.md
├── .gitignore
├── firmware/                   # Đức
│   ├── platformio.ini
│   ├── boards/
│   ├── include/
│   ├── src/
│   └── data/                   # trang web chạy trên ESP32
├── coreiot/                    # Đức
│   ├── setup_coreiot.js        # + ô kết quả AI, alarm AI (Khánh Vy)
│   ├── coreiot_device_sim.py
│   ├── coreiot_gateway.py      # gateway T08 (+ attributes, proxy OTA: Khánh Vy giúp An Lộc)
│   ├── .env.example
│   └── README.md
├── gateway/                    # An Lộc (Khánh Vy làm giúp)
│   ├── broker/broker.py        # broker MQTT local (amqtt)
│   ├── requirements.txt
│   └── README.md               # kiến trúc gateway, cách chạy
├── tools/                      # An Lộc (Khánh Vy làm giúp)
│   └── latency/                # mqtt_rpc_latency.py, coreiot_latency.py
├── voice/                      # An Lộc (Khánh Vy làm giúp), N02
│   └── voice_control.py
├── ai/                         # Khánh Vy (T09, N01)
│   ├── HERA/                   # trợ lý LLM, AI phát hiện sự kiện, API cổng 3002 (không database)
│   │   └── models/             # mô hình đã train (anomaly_iforest.joblib)
│   ├── ml/                     # sinh dữ liệu mock, train/đánh giá, xuất dữ liệu CoreIOT, phát lại để demo
│   ├── evaluation/
│   ├── requirements.txt
│   └── .env.example
├── webapp/                     # Khánh Vy (T10, N06)
│   └── frontend/               # React dashboard phụ, lấy dữ liệu từ HERA API, không đăng nhập
├── docs/
│   ├── folder-structure.md
│   ├── report/
│   ├── images/
│   └── references.md
└── demo/
```
