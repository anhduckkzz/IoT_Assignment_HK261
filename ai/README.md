# AI trên gateway và trợ lý ảo LLM (T09, N01)

Mang sang từ repo cũ `hera-aiot/backend/HERA`. Phần này chạy trên máy tính (gateway), đọc dữ liệu cảm biến từ broker MQTT local, phân tích và điều khiển thiết bị qua RPC.

| Thư mục / file | Vai trò |
|---|---|
| `HERA/api_server.py` | HTTP API cổng 3002 cho dashboard web: chat với trợ lý, điều khiển thiết bị, TTS |
| `HERA/main.py` | Dựng runtime dùng chung (LLM, MQTT, bộ nhớ, công cụ) |
| `HERA/agents/` | Orchestrator, agent điều khiển thiết bị, agent tìm kiếm web |
| `HERA/services/event_detector.py` | AI trên gateway (T09): phát hiện sự kiện từ dữ liệu cảm biến |
| `HERA/services/ai_result_publisher.py` | Gửi kết quả AI vào topic `hera/ai/result` và ghi sự kiện vào nhật ký dashboard |
| `HERA/services/anomaly_analyzer.py` | Trả lời câu hỏi "có gì bất thường không" trong chat, dùng chung kết quả AI |
| `HERA/services/telemetry_report.py` | Báo cáo tình trạng cảm biến |
| `HERA/domain/devices/` | Danh mục thiết bị và lệnh RPC gửi xuống board |
| `HERA/core/mqtt_manager.py` | Client MQTT: nhận telemetry, attributes, gửi RPC (lấy từ `hera-aiot/backend/MQTT_Broker`, phần broker đã tách sang `gateway/broker`) |
| `HERA/adapters/voice_adapter.py` | Nhận giọng nói (dùng chung với N02) |
| `HERA/test/tests_device_behavior.py` | 31 test hành vi (điều khiển 3 thiết bị, AI phát hiện sự kiện) |
| `evaluation/` | Script đánh giá agent AI |

## AI trên gateway (T09)

Firmware mới bỏ TinyML nên việc phát hiện bất thường chạy trên PC. Mỗi bản tin telemetry được đưa vào `EventDetector`:

- **Luật ngưỡng**, cùng ngưỡng với CoreIOT: gas >= 600 ppm (`gas_leak`), nhiệt độ > 35 °C, độ ẩm < 30 % hoặc > 80 %, ánh sáng < 10 %.
- **Thống kê**: z-score của mẫu mới so với 60 mẫu gần nhất. Lệch từ 3 độ lệch chuẩn trở lên là `sudden_change`, kể cả khi vẫn trong ngưỡng.
- Kết quả gồm `status` (normal/warning/critical), `score` 0..1, `event` và `message`. Kết quả được gửi vào `hera/ai/result` ngay khi trạng thái đổi, và cứ 10 s gửi lại một lần. Gateway đẩy lên CoreIOT thành `ai_status`, `ai_event`, `ai_score`, `ai_message`. Khi có sự kiện, nó cũng được ghi vào nhật ký sự kiện của dashboard (N06). API: `GET /api/ai/latest`.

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

Cần có broker MQTT local (xem `gateway/`) và Ollama hoặc key OpenRouter cho phần chat. MongoDB dùng để lưu lịch sử; nếu không kết nối được, API vẫn chạy với cấu hình mặc định.

```powershell
cd ai\HERA
python api_server.py
```

