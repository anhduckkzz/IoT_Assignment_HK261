# Dashboard giám sát, điều khiển và ghi nhận sự kiện (T10, N06)

Mang sang từ repo cũ `hera-aiot`.

| Thư mục | Nguồn cũ | Vai trò |
|---|---|---|
| `frontend/` | `frontend/hera-dashboard` | React + Vite: đăng nhập, giá trị cảm biến, biểu đồ, nút điều khiển, sơ đồ nhà, nhật ký sự kiện, chat với trợ lý |
| `backend/` | `backend/Database` | Express + MongoDB, cổng 3001: đăng nhập, telemetry, nhật ký sự kiện (N06), lịch sử chat, cấu hình model |

Trang chủ hiển thị 4 cảm biến theo đề (nhiệt độ, độ ẩm DHT20; gas MQ2 theo ppm, ngưỡng 600; ánh sáng theo %), thẻ **Gateway AI analysis** (kết quả T09, lấy từ `GET /api/ai/latest`), 3 nút Quick Controls, sơ đồ nhà, và nhật ký sự kiện có cả sự kiện do AI ghi.

Điều khiển thiết bị đi qua HERA API (`ai/HERA/api_server.py`, cổng 3002), API này gửi RPC `setStateFAN`, `setStateRELAY`, `setStateRGB` với params `true`/`false`. Dashboard chỉ còn 3 nút bật/tắt: đèn RGB, quạt, relay (TV). Các chế độ Movie/Sleep/Away cũng chỉ bật/tắt 3 thiết bị này.

## Chạy

Cần MongoDB chạy ở `mongodb://localhost:27017` (đổi bằng biến môi trường `MONGODB_URI`, `MONGODB_DB`). Ngưỡng cảm biến hiển thị được đọc từ `.env` ở gốc repo.

```powershell
cd webapp\backend
npm install
mongosh init_dbs.js  # script mongosh: tạo collection, device và tài khoản mẫu, chạy một lần
node server.js
```

```powershell
cd webapp\frontend
npm install
npm run dev
```

Biến môi trường của frontend (tùy chọn, file `webapp/frontend/.env`): `VITE_API_BASE_URL` (mặc định `http://localhost:3001`), `VITE_HERA_API_BASE_URL` (mặc định `http://localhost:3002`).
