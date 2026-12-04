# Đo độ trễ (chương 4, đo kiểm)

| Script | Đo gì | Cần |
|---|---|---|
| `mqtt_rpc_latency.py` | RPC khứ hồi trên broker local: gửi `setStateRGB` và chờ board trả lời | Board hoặc sim nối vào broker PC |
| `coreiot_latency.py` | Thiết bị → CoreIOT (uplink) và nút bấm dashboard → thiết bị (downlink, `rpc/twoway`) | Tài khoản CoreIOT, token device |

```powershell
pip install paho-mqtt requests
python tools\latency\mqtt_rpc_latency.py --broker 127.0.0.1 --count 50 --toggle
python tools\latency\coreiot_latency.py --count 20 --skip-uplink     # board/gateway đang chạy
python tools\latency\coreiot_latency.py --count 20 --skip-downlink   # tắt board/gateway trước (dùng chung token)
```

`coreiot_latency.py` đọc `COREIOT_USERNAME`, `COREIOT_PASSWORD`, `COREIOT_TOKEN` từ biến môi trường hoặc `coreiot/.env` (không commit).

Kết quả lưu vào `tools/latency/results/` (CSV và file tóm tắt JSON: mean, median, p95, min, max), dùng cho bảng 4.1 trong báo cáo.

Đã chạy `mqtt_rpc_latency.py` với sim: 10/10 thành công, trung bình khoảng 2 ms trên localhost. `coreiot_latency.py` **chưa chạy với CoreIOT thật**.
