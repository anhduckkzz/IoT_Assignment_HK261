# IoT Gateway trên PC (T08)

## Kiến trúc: mô hình IoT Gateway

Đề yêu cầu T08: gateway trên PC gom dữ liệu, gửi lên CoreIOT, **nhận lệnh từ CoreIOT rồi phân phối xuống thiết bị trong mạng local**. Vì vậy board không nối thẳng CoreIOT nữa mà nối vào broker trên PC:

```
 Board Yolo UNO ──MQTT──► Broker local (PC :1883) ◄──► coreiot_gateway.py ◄──MQTT──► CoreIOT
  (hoặc sim)               ▲            ▲                │  (token device)            (dashboard,
                           │            │                │                            RuleChain, alarm, OTA)
                 HERA AI + API :3002   voice/            └─ proxy OTA :8080 ──HTTPS──► app.coreiot.io
                 (T09, N01, hera/ai/result)
                           ▲
                 Dashboard web :5173 + backend :3001 (T10, N06)
```

- Firmware **không phải sửa**. Trên trang cấu hình của board (WiFi `HEAR-Board-Config`, 192.168.4.1), nhập:
  - Server: **IP của PC** chạy broker, ví dụ `192.168.1.10` (PC và board cùng WiFi).
  - Cổng: `1883`.
  - Token: **access token thật** của device `IoT_Assignment_HERA` (broker local chấp nhận mọi token, nhưng OTA cần token thật).
- `coreiot_gateway.py` đăng nhập CoreIOT bằng chính token đó nên CoreIOT coi gateway là device. Dashboard, RuleChain (gas cao bật quạt), alarm vẫn chạy như cũ, chỉ là lệnh đi qua gateway.
- Chiều lên: telemetry, client attributes (`fan_state`...), yêu cầu shared attributes, phản hồi RPC, kết quả AI (`hera/ai/result` → `ai_status`, `ai_event`, `ai_score`, `ai_message`).
- Chiều xuống: RPC (`setStateFAN/RELAY/RGB`), shared attributes (`fw_*` cho OTA, ngưỡng), phản hồi attributes.
- **OTA (T14) qua gateway:** khi server là IP, firmware tải file ở `http://<IP>:8080/api/v1/<token>/firmware?...`. Gateway mở cổng 8080 và chuyển yêu cầu đó tới `https://app.coreiot.io`, nên OTA vẫn chạy mà không cần sửa firmware.
- Dự phòng khi không có PC: đặt lại server `app.coreiot.io` trên trang cấu hình, board nối thẳng CoreIOT (dashboard, RuleChain, OTA vẫn chạy, chỉ mất AI và dashboard local).

## Chạy

```powershell
pip install -r gateway\requirements.txt
copy coreiot\.env.example coreiot\.env     # điền COREIOT_TOKEN, KHÔNG commit
```

Mỗi lệnh một terminal:

```powershell
python gateway\broker\broker.py                       # broker 0.0.0.0:1883 (bỏ qua nếu đã có Mosquitto)
python coreiot\coreiot_gateway.py                     # gateway + proxy OTA :8080
python coreiot\coreiot_device_sim.py --gas-spike      # chỉ khi chưa có board: đặt COREIOT_HOST=127.0.0.1
```

Tường lửa Windows phải cho phép cổng 1883 và 8080 (board kết nối vào PC).

Kiểm tra nhanh: gateway in `up v1/devices/me/telemetry ...` mỗi 5 s; bấm công tắc trên dashboard CoreIOT thì gateway in `down v1/devices/me/rpc/request/...` và board đổi trạng thái.

## Đã kiểm tra

Đã chạy thử trên PC với thiết bị mô phỏng, Mosquitto làm broker local và một broker giả làm CoreIOT: telemetry lên, RPC từ "CoreIOT" xuống có phản hồi, `relay_state` lên, 6 bản tin `ai_*` lên, HERA điều khiển được qua broker. **Chưa thử với CoreIOT thật và board thật** (cần làm ở buổi lên trường).
