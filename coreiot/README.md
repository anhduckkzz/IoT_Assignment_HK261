# CoreIOT (app.coreiot.io)

Cấu hình trên CoreIOT cho đồ án. Dựng lại trên tài khoản mới: đăng nhập app.coreiot.io, mở Console (F12), dán nội dung `setup_coreiot.js` rồi Enter.

| Thành phần | Tên | Vai trò |
|---|---|---|
| Device | `IoT_Assignment_HERA` | Thiết bị chính (Yolo UNO ESP32-S3) |
| Device profile | `IoT_Assignment_Profile` | 3 alarm rule (T13), dùng rule chain bên dưới |
| Rule chain | `IoT_Assignment_RuleChain` | Lưu dữ liệu, gas vượt ngưỡng thì gửi RPC `setStateFAN` (T12), có vùng trễ 100 |
| Dashboard | `IoT_Assignment_HERA Dashboard` | 4 thẻ giá trị, 2 biểu đồ, 4 công tắc, bảng cảnh báo (T11) |

Shared attributes của device: `gas_threshold` (600), `temp_threshold` (35), `auto_mode` (true), `telemetry_interval_ms` (5000), `rgb_color` (#FFFFFF).

Alarm: Gas vượt ngưỡng (Critical, theo `gas_threshold`), Nhiệt độ cao (Major, theo `temp_threshold`), Độ ẩm thấp (Warning, dưới 30 %).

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

# Gateway: broker local (firmware) <-> CoreIOT (T08); kết quả AI gửi vào topic hera/ai/result
python coreiot/coreiot_gateway.py --local-host 127.0.0.1 --local-port 1883
```
