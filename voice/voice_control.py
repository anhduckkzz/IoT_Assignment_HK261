"""Voice control (N02): ra lenh bang giong noi de bat/tat quat, relay, den RGB.

Luong: micro -> SpeechRecognition (Google STT, tieng Viet) -> cau lenh van ban.
  * Cau lenh ro rang ("bat quat", "tat den", "bat tat ca") duoc hieu ngay tai
    may (khong can LLM) va goi HERA API: POST /api/devices/<target>/state.
    HERA gui RPC setStateFAN / setStateRELAY / setStateRGB xuong board.
  * Cau khac (hoi nhiet do, "co bat thuong khong"...) gui sang tro ly LLM
    POST /api/assistant/message; cau tra loi duoc doc lai bang gTTS neu co --speak.

Trong dashboard web cung co nut micro o khung chat (Web Speech API), dung chung
HERA API nay.

Chay (can HERA API: python ai/HERA/api_server.py):
  python voice/voice_control.py                 # nghe micro lien tuc
  python voice/voice_control.py --text "bật quạt"  # thu khong can micro
  python voice/voice_control.py --speak          # doc cau tra loi cua tro ly

Micro can them: pip install pyaudio
"""
from __future__ import annotations

import argparse
import os
import re
import tempfile
import unicodedata

import requests

HERA_API = os.getenv("HERA_API_BASE_URL", "http://localhost:3002")

# target HERA -> cac tu khoa (da bo dau, chu thuong)
TARGET_KEYWORDS = {
    "all_devices": ("tat ca", "moi thiet bi", "toan bo", "het"),
    "mini_fan": ("quat", "fan"),
    "relay": ("relay", "ro le", "tivi", "ti vi", "tv"),
    "neo_led": ("den", "rgb", "light", "led"),
}
ON_WORDS = ("bat", "mo", "turn on", "on")
OFF_WORDS = ("tat", "dong", "turn off", "off")
LABELS = {"mini_fan": "quạt", "relay": "relay (TV)", "neo_led": "đèn RGB", "all_devices": "tất cả thiết bị"}


def fold(text: str) -> str:
    """Bo dau tieng Viet, chu thuong, gon khoang trang."""
    text = text.replace("đ", "d").replace("Đ", "D")
    text = "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")
    return " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())


def has_word(text: str, word: str) -> bool:
    return re.search(rf"(^| ){re.escape(word)}( |$)", text) is not None


def parse_command(text: str) -> tuple[list[tuple[str, bool]], str]:
    """Tra ve danh sach (target, state). Ho tro 'bat quat va tat den'."""
    folded = fold(text)
    actions: list[tuple[str, bool]] = []
    # tach theo "va", "roi", dau phay
    for part in re.split(r" (?:va|roi|sau do|and) ", folded):
        state = None
        positions = []
        for w in ON_WORDS:
            if has_word(part, w):
                positions.append((part.find(w), True))
        for w in OFF_WORDS:
            if has_word(part, w):
                positions.append((part.find(w), False))
        if positions:
            state = min(positions)[1]  # dong tu xuat hien dau tien
        if state is None and actions:
            state = actions[-1][1]  # "bat quat va den"
        if state is None:
            continue
        for target, words in TARGET_KEYWORDS.items():
            if any(has_word(part, w) for w in words):
                actions.append((target, state))
                break
    return actions, folded


def set_state(target: str, state: bool) -> str:
    r = requests.post(f"{HERA_API}/api/devices/{target}/state",
                      json={"state": state, "session_id": "voice", "user_id": "voice"}, timeout=15)
    data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    verb = "Đã bật" if state else "Đã tắt"
    if r.ok and data.get("ok") is True and data.get("confirmation") == "firmware_ack":
        return f"Thiết bị đã phản hồi lệnh {'bật' if state else 'tắt'}: {LABELS[target]} (chưa xác nhận tải vật lý)"
    return f"Không điều khiển được {LABELS[target]}: {data.get('reason') or data.get('error') or r.status_code}"


def ask_assistant(text: str) -> str:
    r = requests.post(f"{HERA_API}/api/assistant/message",
                      json={"text": text, "session_id": "voice", "user_id": "voice", "source": "voice"},
                      timeout=60)
    data = r.json()
    if not data.get("ok"):
        return f"Trợ lý lỗi: {data.get('message') or data.get('error')}"
    return data.get("text") or ""


def speak(text: str) -> None:
    try:
        r = requests.post(f"{HERA_API}/api/assistant/tts", json={"text": text, "lang": "vi"}, timeout=30)
        r.raise_for_status()
    except requests.RequestException as e:
        print("TTS loi:", e)
        return
    path = os.path.join(tempfile.gettempdir(), "hera_voice_reply.mp3")
    with open(path, "wb") as fh:
        fh.write(r.content)
    if os.name == "nt":
        os.startfile(path)  # mo bang trinh phat mac dinh
    else:
        print("Da luu am thanh:", path)


def handle(text: str, use_speak: bool) -> str:
    actions, _ = parse_command(text)
    if actions:
        reply = ". ".join(set_state(t, s) for t, s in actions)
    else:
        reply = ask_assistant(text)
    print("HERA:", reply)
    if use_speak:
        speak(reply)
    return reply


def listen_loop(use_speak: bool, language: str) -> None:
    import speech_recognition as sr

    rec = sr.Recognizer()
    with sr.Microphone() as mic:
        rec.adjust_for_ambient_noise(mic, duration=1)
        print("Dang nghe... (Ctrl+C de thoat)")
        while True:
            audio = rec.listen(mic, phrase_time_limit=6)
            try:
                text = rec.recognize_google(audio, language=language)
            except sr.UnknownValueError:
                continue
            except sr.RequestError as e:
                print("Loi dich vu nhan dang:", e)
                continue
            print("Ban:", text)
            try:
                handle(text, use_speak)
            except requests.RequestException as e:
                print("Khong goi duoc HERA API:", e)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", help="xu ly mot cau lenh van ban thay cho micro")
    ap.add_argument("--speak", action="store_true", help="doc cau tra loi bang gTTS")
    ap.add_argument("--language", default="vi-VN")
    a = ap.parse_args()
    if a.text:
        handle(a.text, a.speak)
    else:
        try:
            listen_loop(a.speak, a.language)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
