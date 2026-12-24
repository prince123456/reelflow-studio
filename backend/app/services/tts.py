"""edge-tts voiceover. Also returns word timings, used if Whisper is unavailable."""
import asyncio
import time
from pathlib import Path

import edge_tts

FALLBACK_VOICES = [
    ("en-US-AriaNeural", "Female"), ("en-US-GuyNeural", "Male"), ("en-US-JennyNeural", "Female"),
    ("en-US-AndrewNeural", "Male"), ("en-GB-SoniaNeural", "Female"), ("en-GB-RyanNeural", "Male"),
    ("en-IN-NeerjaNeural", "Female"), ("en-IN-PrabhatNeural", "Male"), ("hi-IN-SwaraNeural", "Female"),
    ("hi-IN-MadhurNeural", "Male"), ("gu-IN-DhwaniNeural", "Female"), ("gu-IN-NiranjanNeural", "Male"),
]
_voices: list[dict] | None = None


def voices() -> list[dict]:
    global _voices
    if _voices is None:
        try:
            found = asyncio.run(asyncio.wait_for(edge_tts.list_voices(), 10))
            _voices = sorted(({"id": v["ShortName"], "gender": v["Gender"]} for v in found), key=lambda v: v["id"])
        except Exception:
            return [{"id": i, "gender": g} for i, g in FALLBACK_VOICES]
    return _voices


async def _stream(text: str, voice: str, dest: Path) -> list[dict]:
    words = []
    communicate = edge_tts.Communicate(text, voice, boundary="WordBoundary")
    with dest.open("wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / 1e7  # 100 ns units
                words.append({"word": chunk["text"], "start": start, "end": start + chunk["duration"] / 1e7})
    return words


def synthesize(text: str, voice: str, dest: Path) -> list[dict]:
    error = None
    for attempt in range(3):
        try:
            words = asyncio.run(asyncio.wait_for(_stream(text, voice, dest), 120))
            if dest.stat().st_size:
                return words
            error = "empty audio"
        except Exception as exc:
            error = exc
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Voiceover failed for voice {voice}: {error}")
