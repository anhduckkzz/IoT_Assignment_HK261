# Dashboard giám sát, điều khiển và ghi nhận sự kiện (T10, N06)

Mang sang từ repo cũ `hera-aiot` (`frontend/hera-dashboard`). Đây là dashboard phụ chạy trên gateway, để cộng điểm T10 và N06. Dashboard chính của dự án là CoreIOT (app.coreiot.io).

- **Không đăng nhập, không database:** trang chỉ hiển thị dữ liệu và gửi lệnh bật/tắt.
- **Không có backend riêng:** toàn bộ dữ liệu lấy từ HEAR API (`ai/HEAR/api_server.py`, cổng 3002). Backend Node + MongoDB cũ đã bỏ.

Trang chủ gồm:
- 3 cảm biến của board: nhiệt độ, độ ẩm (DHT20) và ánh sáng (%).
- Thẻ **Gateway AI analysis**: kết quả T09, gồm điểm của mô hình học máy.
- 2 nút Quick Controls: đèn RGB, quạt.
- Sơ đồ nhà và ô LCD hiển thị cùng lúc mọi trang của màn hình LCD 16x2 trên board.
- Nhật ký sự kiện (N06): lệnh điều khiển, hành động của trợ lý, sự kiện do AI phát hiện.

Trang Analytics vẽ biểu đồ từ lịch sử trong RAM của HEAR (tối đa 24 giờ).

Điều khiển thiết bị: HEAR gửi RPC `setStateFAN`, `setStateRGB` với params `true`/`false`.

| API của HEAR dùng cho dashboard | Nội dung |
|---|---|
| `GET /api/sensors/latest`, `GET /api/sensors/stream` (SSE) | Dữ liệu mới nhất |
| `GET /api/telemetry?limit=&from=&to=` | Dữ liệu cho biểu đồ |
| `GET /api/ai/latest` | Kết quả AI |
| `GET/POST /api/activity-logs` | Nhật ký sự kiện |
| `POST /api/devices/{target}/state` | Bật/tắt thiết bị |
| `POST /api/assistant/message`, `/api/assistant/tts` | Trợ lý LLM, giọng nói |

## Chạy

Chạy HEAR API trước (xem `ai/README.md`), rồi:

```powershell
cd webapp\frontend
npm install
npm run dev
```

Biến môi trường (tùy chọn, file `webapp/frontend/.env`): `VITE_HEAR_API_BASE_URL` (mặc định `http://localhost:3002`).
