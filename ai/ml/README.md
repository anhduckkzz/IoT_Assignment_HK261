# Mô hình phát hiện bất thường cho AI trên gateway (T09)

Board không chạy TinyML, nên mô hình chạy trên PC (gateway). Dữ liệu đầu vào là 3 cảm biến của board: nhiệt độ, độ ẩm (DHT20) và ánh sáng (%). Board không có cảm biến gas (đã bỏ MQ2). Dự án không dùng database.

## Dữ liệu

Trên máy có sẵn MongoDB với 51.484 điểm telemetry từ repo cũ `hera-aiot`, nhưng toàn bộ là dữ liệu của trình mô phỏng cũ, khác thang đo của firmware mới (độ ẩm lên tới 105 %, gas trung bình khoảng 145) và không có dữ liệu board thật. Vì vậy mô hình được train trên **dữ liệu mock** do `generate_mock_data.py` sinh ra (seed cố định nên chạy lại ra đúng dữ liệu cũ):

- 5 giây một mẫu, giống firmware. Phần train: 3 ngày dữ liệu bình thường (51.840 mẫu). Phần test: 2 ngày (34.560 mẫu).
- Hành vi bình thường: chu kỳ ngày đêm, độ ẩm đi ngược nhiệt độ, nhiễu cảm biến, đèn phòng bật lúc 18:30–23:00, giờ nấu ăn trưa và tối (nóng và ẩm hơn khoảng 30 phút).
- Phần test được chèn 48 sự kiện bất thường có gán nhãn, 6 kiểu, mỗi kiểu 8 lần:

| Kiểu | Mô tả | Luật ngưỡng có bắt được không |
|---|---|---|
| `overheat` | Nhiệt độ tăng dần vượt 35 °C | Có |
| `temp_spike` | Nhiệt độ tăng 4–7 °C trong khoảng 1 phút, thường vẫn dưới 35 °C | Một phần |
| `humidity_drop` | Độ ẩm giảm đột ngột 15–25 %, vẫn trên 30 % | Không |
| `sensor_stuck` | DHT20 bị treo, nhiệt độ và độ ẩm đứng yên 10–20 phút | Không |
| `light_flicker` | Ánh sáng nhảy liên tục giữa tối và sáng | Không |
| `light_dropout` | Ánh sáng khoảng 0 % giữa ban ngày (rút dây cảm biến) | Không |

## Mô hình

Code chung cho lúc train và lúc chạy nằm ở `ai/HEAR/services/ml_features.py` và `ai/HEAR/services/ml_model.py`.

- **14 đặc trưng mỗi mẫu:**
  - giá trị của 3 cảm biến;
  - độ lệch so với 1 phút trước;
  - log độ lệch chuẩn trong 1 phút (cảm biến treo thì bằng 0, ánh sáng nhấp nháy thì rất lớn);
  - độ lệch so với trung vị của 1 giờ qua;
  - giờ trong ngày (sin, cos).
- **Hai phần, đều học không giám sát trên dữ liệu bình thường:**
  - **Isolation Forest** (scikit-learn): bắt những kết hợp lạ, ví dụ ánh sáng 0 % lúc trưa.
  - **Robust z-score** (median/MAD học từ dữ liệu): bắt giá trị nằm ngoài dải đã thấy, ví dụ độ lệch chuẩn bằng 0 khi cảm biến treo. Isolation Forest không xếp hạng được giá trị vượt ngoài dải train, nên cần phần này bù vào.
- **Hiệu chỉnh điểm:** mỗi phần quy về thang 0..1. Điểm 0,5 ứng với phân vị 99,9 của dữ liệu bình thường (ngưỡng quyết định). Điểm cuối cùng là max của hai phần.
- **Giảm báo nhầm:** chỉ báo khi có 2 mẫu liên tiếp vượt ngưỡng.
- **Kích thước và tốc độ:** file `ai/HEAR/models/anomaly_iforest.joblib` nặng khoảng 706 KB. Chấm một mẫu mất khoảng 18 ms, trong khi firmware gửi 5 s một mẫu.

## Kết quả trên tập test (`results/metrics.json`)

| | Precision | Recall | F1 | Sự kiện bắt được | Báo nhầm (lần/giờ) |
|---|---|---|---|---|---|
| Chỉ luật ngưỡng (trước khi có mô hình) | 1,000 | 0,238 | 0,384 | 31 % | 0 |
| Chỉ Isolation Forest | 0,986 | 0,143 | 0,249 | 60 % | 0,10 |
| Chỉ robust z-score | 0,934 | 0,886 | 0,909 | 100 % | 0,12 |
| **Mô hình (cả hai)** | **0,933** | **0,894** | **0,913** | **100 %** | **0,17** |

- **Độ trễ phát hiện trung bình:**
  - `humidity_drop`, `light_dropout`: 5 s;
  - `light_flicker`: 10 s;
  - `temp_spike`: 15 s;
  - `sensor_stuck`: 64 s (cần đủ 1 phút dữ liệu đứng yên);
  - `overheat`: 227 s (nhiệt độ tăng dần).
- **Cách tính báo nhầm:** đếm số đợt báo sai trên dữ liệu bình thường. Hai phút ngay sau khi một sự kiện kết thúc không tính, vì lúc đó cảnh báo chỉ đang tắt trễ do cửa sổ 1 phút vẫn còn dữ liệu bất thường. 7 đợt báo nhầm còn lại chủ yếu rơi vào lúc bật đèn buổi tối.
- **Giới hạn:** đây là kết quả trên dữ liệu mock do chính nhóm sinh ra. Cần train lại bằng dữ liệu thật của board (bên dưới) và ghi rõ điều này trong báo cáo.

## Chạy

```powershell
pip install -r ai\requirements.txt
python ai\ml\generate_mock_data.py          # sinh ai/ml/data/mock_telemetry.csv
python ai\ml\train_anomaly_model.py         # train + đánh giá, ghi model và metrics.json
```

Train lại bằng dữ liệu thật của board, lấy từ lịch sử telemetry trên CoreIOT (không cần database):

```powershell
python ai\ml\export_coreiot_telemetry.py --hours 24
python ai\ml\train_anomaly_model.py --data ai\ml\data\coreiot_telemetry.csv
```

Demo không cần board: phát lại dữ liệu test vào broker local, HEAR sẽ phát hiện các đoạn bất thường và hiển thị trên dashboard web và CoreIOT.

```powershell
python ai\ml\replay_telemetry.py --anomaly sensor_stuck --lead-min 3 --speed 2
```

Đã thử trên máy: HEAR bắt được "cảm biến độ ẩm có thể bị treo" (điểm 1,00), sự kiện hiện trên dashboard web, và nút bật quạt trên web điều khiển được thiết bị phát lại.
