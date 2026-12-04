# AI trên gateway và trợ lý ảo LLM (T09, N01)

Mang sang từ repo cũ `hera-aiot/backend/HERA`. Phần này chạy trên máy tính (gateway), đọc dữ liệu cảm biến từ broker MQTT local, phân tích và điều khiển thiết bị qua RPC.

| Thư mục / file | Vai trò |
|---|---|
| `HERA/api_server.py` | HTTP API cổng 3002 cho dashboard web: chat với trợ lý, điều khiển thiết bị, TTS |
| `HERA/main.py` | Dựng runtime dùng chung (LLM, MQTT, bộ nhớ, công cụ) |
| `HERA/agents/` | Orchestrator, agent điều khiển thiết bị, agent tìm kiếm web |
| `HERA/services/event_detector.py` | AI trên gateway (T09): luật ngưỡng + mô hình đã train |
| `HERA/services/ml_features.py`, `ml_model.py` | Đặc trưng và mô hình (Isolation Forest + robust z-score), dùng chung lúc train và lúc chạy |
| `HERA/models/anomaly_iforest.joblib` | File mô hình đã train |
| `HERA/dashboard_api.py` | Dữ liệu cho dashboard web: telemetry, stream, nhật ký sự kiện, lịch sử chat (trong RAM) |
| `ml/` | Sinh dữ liệu mock, train và đánh giá, xuất dữ liệu thật từ CoreIOT, phát lại dữ liệu để demo |
| `HERA/services/ai_result_publisher.py` | Gửi kết quả AI vào topic `hera/ai/result` và ghi sự kiện vào nhật ký dashboard |
| `HERA/telemetry/history.py` | Lịch sử telemetry trong RAM (24 giờ), thay cho database |
| `HERA/services/anomaly_analyzer.py` | Trả lời câu hỏi "có gì bất thường không" trong chat, dùng chung kết quả AI |
| `HERA/services/telemetry_report.py` | Báo cáo tình trạng cảm biến |
| `HERA/domain/devices/` | Danh mục thiết bị và lệnh RPC gửi xuống board |
| `HERA/core/mqtt_manager.py` | Client MQTT: nhận telemetry, attributes, gửi RPC (lấy từ `hera-aiot/backend/MQTT_Broker`, phần broker đã tách sang `gateway/broker`) |
| `HERA/adapters/voice_adapter.py` | Nhận giọng nói (dùng chung với N02) |
| `HERA/test/tests_device_behavior.py` | 31 test hành vi (điều khiển 3 thiết bị, AI phát hiện sự kiện) |
| `evaluation/` | Script đánh giá agent AI |

## AI trên gateway (T09)

Firmware mới bỏ TinyML, và board không có cảm biến gas (chỉ còn DHT20 và cảm biến ánh sáng), nên việc phát hiện bất thường chạy trên PC. Mỗi bản tin telemetry được đưa vào `EventDetector`:

- **Luật ngưỡng**, cùng ngưỡng với CoreIOT: nhiệt độ > 35 °C, độ ẩm < 30 %; các mức chỉ để thông tin: độ ẩm > 80 %, nhiệt độ < 25 °C, ánh sáng < 10 %.
- **Mô hình học máy đã train** (`models/anomaly_iforest.joblib`): Isolation Forest + robust z-score. Bắt được những gì ngưỡng cố định bỏ sót: thay đổi đột ngột trong ngưỡng, DHT20 bị treo, ánh sáng không hợp giờ, ánh sáng nhấp nháy. Trên dữ liệu test bắt được 100 % sự kiện, trong khi luật ngưỡng chỉ bắt được 31 %. Chi tiết, cách train và số liệu xem [ai/ml/README.md](ml/README.md).
- Kết quả gồm `status` (normal/warning/critical), `score` 0..1, `event` và `message`. Kết quả được gửi vào `hera/ai/result` ngay khi trạng thái đổi, và cứ 10 s gửi lại một lần. Gateway đẩy lên CoreIOT thành `ai_status`, `ai_event`, `ai_score`, `ai_ml_score`, `ai_message`. Khi có sự kiện, nó cũng được ghi vào nhật ký sự kiện của dashboard (N06). API: `GET /api/ai/latest`.

Chạy test:

```powershell
cd ai\HERA
python test\tests_device_behavior.py
```

## Thiết bị và lệnh điều khiển

Board mới chỉ có 3 thiết bị bật/tắt. AI và dashboard gửi đúng lệnh mà firmware và CoreIOT dùng:

| Target nội bộ | Thiết bị | Lệnh RPC (params `true`/`false`) | Trạng thái đọc về |
|---|---|---|---|
| `mini_fan` | Quạt mini | `setStateFAN` | attribute `fan_state` |
| `relay` | Relay (TV) | `setStateRELAY` | attribute `relay_state` |
| `neo_led` | Đèn RGB | `setStateRGB` | attribute `rgb_state` |

So với repo cũ: bỏ `main_led`, `ws2812` và các lệnh chỉnh độ sáng, tốc độ quạt, màu (`setFanSpeed`, `setStripBrightness`...) vì firmware mới không hỗ trợ. Tool `set_device_value` không còn được đưa cho LLM.

## Chạy

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r ai\requirements.txt
copy ai\.env.example .env      # file .env ở gốc repo, điền key LLM, KHÔNG commit
```

Cần có broker MQTT local (xem `gateway/`) và Ollama hoặc key OpenRouter cho phần chat.

**Không dùng database.** Lịch sử telemetry (24 giờ), nhật ký sự kiện, lịch sử chat, bộ nhớ hội thoại và cấu hình model đều nằm trong RAM, khởi động lại API thì mất. Lịch sử lâu dài của cảm biến đã có trên CoreIOT.

```powershell
cd ai\HERA
python api_server.py
```

