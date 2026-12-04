# CoreIOT (app.coreiot.io)

Cấu hình trên CoreIOT cho đồ án. Dựng lại trên tài khoản mới: đăng nhập app.coreiot.io, mở Console (F12), dán nội dung `setup_coreiot.js` rồi Enter.

| Thành phần | Tên | Vai trò |
|---|---|---|
| Device | `IoT_Assignment_HERA` | Thiết bị chính (Yolo UNO ESP32-S3) |
| Device profile | `IoT_Assignment_Profile` | 4 alarm rule (T13, có alarm AI của T09), dùng rule chain bên dưới |
| Rule chain | `IoT_Assignment_RuleChain` | Lưu dữ liệu, gas vượt ngưỡng thì gửi RPC `setStateFAN` (T12), có vùng trễ 100 |
| Dashboard | `IoT_Assignment_HERA Dashboard` | 4 thẻ giá trị, 2 biểu đồ, 4 công tắc, bảng cảnh báo (T11), 4 ô kết quả AI (T09) |

Shared attributes của device: `gas_threshold` (600), `temp_threshold` (35), `auto_mode` (true), `telemetry_interval_ms` (5000), `rgb_color` (#FFFFFF).

Alarm: Gas vượt ngưỡng (Critical, theo `gas_threshold`), Nhiệt độ cao (Major, theo `temp_threshold`), Độ ẩm thấp (Warning, dưới 30 %), AI phát hiện bất thường (Major, `ai_score` >= 0.8, xóa khi < 0.4).

### Kết quả AI trên gateway (T09)

AI trên PC (`ai/HERA`) gửi JSON vào topic local `hera/ai/result`; `coreiot_gateway.py` đẩy lên thành telemetry:

| Key | Ý nghĩa |
|---|---|
| `ai_status` | `normal`, `warning`, `critical` |
| `ai_event` | `high_temperature`, `ml_anomaly`, `low_humidity`, `normal`... |
| `ai_score` | điểm bất thường 0..1 |
| `ai_ml_score` | điểm của mô hình học máy 0..1 (xem `ai/ml/README.md`) |
| `ai_message`, `ai_detail` | mô tả tiếng Việt |

Dashboard đã dựng trước khi có phần này: vào dashboard > Edit > Add widget > Cards > Value card, chọn device `IoT_Assignment_HERA`, key `ai_status` (lặp lại cho `ai_event`, `ai_score`, `ai_message`). Alarm AI: Device profiles > `IoT_Assignment_Profile` > Alarm rules > thêm rule `ai_score >= 0.8`.

### Thông báo cảnh báo (T13)

Alarm chỉ hiện trên dashboard. Để có thông báo (web/email), cấu hình trên CoreIOT (tài khoản tenant):

1. Notification center > Recipients > Add: chọn "Platform users", nhóm "Tenant administrators" (hoặc nhập email).
2. Notification center > Templates > Add, loại **Alarm**, kênh **Web** (+ **Email** nếu tài khoản cho gửi mail). Nội dung ví dụ: `${alarmType}: ${alarmSeverity} trên ${alarmOriginatorName}`.
3. Notification center > Rules > Add, trigger **Alarm**, lọc theo device profile `IoT_Assignment_Profile`, các mức Critical/Major/Warning, chọn template và recipients ở trên.
4. Thử: hơ nóng DHT20 (hoặc gửi telemetry `temperature` > 35 bằng sim), chuông thông báo trên CoreIOT sẽ báo "Nhiệt độ cao". Alarm "AI phát hiện bất thường" thử bằng `python ai/ml/replay_telemetry.py --anomaly any` qua gateway.

### Mô hình gateway (T08)

Board có thể nối thẳng CoreIOT hoặc nối qua gateway trên PC (khuyến nghị, để T08, T09, T10 có điểm). Xem [gateway/README.md](../gateway/README.md).

## Giao thức thiết bị

- Telemetry: `v1/devices/me/telemetry` với `temperature` (°C), `humidity` (%), `gas` (ppm), `light` (% 0..100)
- RPC xuống: `setStateFAN`, `setStateRELAY`, `setStateRGB` (params true/false), `getState*`
- Sau khi đổi trạng thái, thiết bị gửi client attribute `fan_state`, `relay_state`, `rgb_state`

## Chạy

```bash
cp coreiot/.env.example coreiot/.env   # điền access token, KHÔNG commit file .env
pip install paho-mqtt requests

# Thiết bị mô phỏng khi chưa có board (--transport http nếu mạng chặn cổng 1883)
python coreiot/coreiot_device_sim.py --gas-spike

# Gateway: broker local (board) <-> CoreIOT (T08), kèm proxy OTA cổng 8080; kết quả AI lấy từ topic hera/ai/result
python gateway/broker/broker.py
python coreiot/coreiot_gateway.py --local-host 127.0.0.1 --local-port 1883

# Thử gateway không cần board: phát lại dữ liệu mock vào broker local
python ai/ml/replay_telemetry.py
```
