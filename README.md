# IoT_Assignment_HK261

Hệ thống nhà thông minh HERA trên YoloUNO (ESP32-S3) và CoreIOT, theo mô hình **IoT Gateway** (đề, mục 2).

| Thư mục | Nội dung | Mã |
|---|---|---|
| [firmware/](firmware) | Firmware board: DHT20, cảm biến ánh sáng, quạt, relay, đèn RGB; web cấu hình; OTA | T07, T14 |
| [coreiot/](coreiot/README.md) | Script dựng CoreIOT (device, dashboard, RuleChain, alarm), gateway, thiết bị mô phỏng | T08, T11, T12, T13 |
| [gateway/](gateway/README.md) | Broker MQTT local trên PC, kiến trúc gateway | T08 |
| [ai/](ai/README.md) | AI trên gateway (luật + mô hình học máy), trợ lý LLM, HERA API | T09, N01 |
| [webapp/](webapp/README.md) | Dashboard phụ trên gateway: giám sát, điều khiển, nhật ký sự kiện | T10, N06 |
| [voice/](voice/README.md) | Ra lệnh bằng giọng nói | N02 |
| [tools/latency/](tools/latency/README.md) | Đo độ trễ cho chương đo kiểm | |

## Chạy toàn bộ (mỗi lệnh một terminal)

```powershell
python gateway\broker\broker.py            # 1. broker MQTT local :1883
python coreiot\coreiot_gateway.py          # 2. gateway <-> CoreIOT, proxy OTA :8080
cd ai\HERA; python api_server.py           # 3. AI + trợ lý + dữ liệu dashboard, API :3002
cd webapp\frontend; npm run dev            # 4. dashboard web (phụ)
```

Board: trên trang cấu hình đặt server là IP của PC, cổng 1883, token của device CoreIOT. Chưa có board thì chạy `python ai\ml\replay_telemetry.py` (phát lại dữ liệu mock, có các đoạn bất thường để demo AI).

Dự án **không dùng database**: dữ liệu lâu dài nằm trên CoreIOT, phần chạy trên PC giữ dữ liệu gần đây trong RAM.

Cấu hình: `copy ai\.env.example .env` (gốc repo) và `copy coreiot\.env.example coreiot\.env`. Không commit các file `.env`.

## Tài liệu

- [Cây thư mục](docs/folder-structure.md)
