# Giọng nói (N02)

Ra lệnh bằng giọng để bật/tắt quạt, đèn RGB. Có hai cách, đều đi qua HEAR API (`ai/HEAR/api_server.py`, cổng 3002), và HEAR gửi RPC `setStateFAN` / `setStateRGB` xuống board.

1. **Trên dashboard web:** nút micro trong khung chat HEAR (Web Speech API của Chrome, tiếng Việt). Câu trả lời được đọc lại bằng gTTS (`/api/assistant/tts`).
2. **Chương trình `voice_control.py` trên PC (gateway):** nghe micro, nhận dạng bằng Google Speech Recognition.
   - Lệnh rõ ràng như "bật quạt", "tắt đèn", "bật quạt và tắt đèn", "tắt hết" được hiểu ngay trên máy, không cần LLM.
   - Câu khác (ví dụ "nhiệt độ bao nhiêu", "có gì bất thường không") được chuyển cho trợ lý LLM (N01).

```powershell
pip install -r voice\requirements.txt
pip install pyaudio                                   # cho micro
python voice\voice_control.py                         # nghe liên tục
python voice\voice_control.py --speak                 # đọc câu trả lời
python voice\voice_control.py --text "bật quạt"       # thử không cần micro
```

Đã thử `--text "tắt quạt và bật đèn"` với sim: HEAR gửi đúng `setStateFAN false` và `setStateRGB true`. **Chưa thử với micro thật.**
