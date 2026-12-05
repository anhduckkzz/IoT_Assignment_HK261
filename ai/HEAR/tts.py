"""Text-to-speech for the assistant's replies (N02): Google TTS, Vietnamese, MP3."""

from __future__ import annotations

import io


def synthesize_speech_mp3(text: str, *, lang: str = "vi") -> bytes:
	clean_text = " ".join(str(text or "").split())
	if not clean_text:
		raise ValueError("TTS text is empty.")
	try:
		from gtts import gTTS
	except ImportError as exc:
		raise RuntimeError("gTTS is required for text-to-speech (pip install gTTS).") from exc
	buffer = io.BytesIO()
	gTTS(text=clean_text, lang=lang).write_to_fp(buffer)
	return buffer.getvalue()
