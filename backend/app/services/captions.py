"""Caption timing (faster-whisper, with TTS timings as fallback) and ASS styling."""
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def _model(name: str):
    from faster_whisper import WhisperModel

    return WhisperModel(name, device="auto", compute_type="int8")


def whisper_words(audio: Path, model_name: str, language: str) -> list[dict]:
    segments, _ = _model(model_name).transcribe(str(audio), language=language, word_timestamps=True)
    words = [{"word": w.word.strip(), "start": w.start, "end": w.end}
             for segment in segments for w in (segment.words or []) if w.word.strip()]
    if not words:
        raise RuntimeError("Whisper found no speech")
    return words


def estimate_words(text: str, duration: float) -> list[dict]:
    """Last resort: spread words over the scene in proportion to their length."""
    tokens = text.split()
    total = sum(len(t) + 1 for t in tokens) or 1
    out, t = [], 0.0
    for token in tokens:
        span = duration * (len(token) + 1) / total
        out.append({"word": token, "start": t, "end": t + span})
        t += span
    return out


def group(words: list[dict], max_words: int, max_chars: int) -> list[dict]:
    lines: list[list[dict]] = []
    current: list[dict] = []
    for word in words:
        if current:
            length = len(" ".join(w["word"] for w in current)) + 1 + len(word["word"])
            pause = word["start"] - current[-1]["end"] > 0.6
            ended = current[-1]["word"].endswith((".", "?", "!", "।"))
            if len(current) >= max_words or length > max_chars or pause or ended:
                lines.append(current)
                current = []
        current.append(word)
    if current:
        lines.append(current)
    cues = [{"text": " ".join(w["word"] for w in line), "start": line[0]["start"], "end": line[-1]["end"]} for line in lines]
    for cue, following in zip(cues, cues[1:]):  # never overlap two cues
        cue["end"] = min(max(cue["end"], cue["start"] + 0.2), following["start"])
    return cues


def _time(seconds: float) -> str:
    cs = max(0, round(seconds * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02}:{s:02}.{cs:02}"


def write_ass(words: list[dict], vertical: bool, dest: Path) -> Path:
    if vertical:
        width, height = 1080, 1920
        # bold, large, centred (Alignment 5)
        style = "Montserrat,100,&H00FFFFFF,&H00000000,&H80000000,-1,1,6,2,5,90,90,0"
        cues = group(words, max_words=3, max_chars=16)
    else:
        width, height = 1920, 1080
        # clean lower third (Alignment 2)
        style = "DejaVu Sans,50,&H00FFFFFF,&H00101010,&H80000000,0,1,3,1,2,200,200,80"
        cues = group(words, max_words=10, max_chars=56)
    font, size, primary, outline, back, bold, border, ow, shadow, align, ml, mr, mv = style.split(",")
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}", "WrapStyle: 0",
        "", "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV",
        f"Style: Cap,{font},{size},{primary},{outline},{back},{bold},{border},{ow},{shadow},{align},{ml},{mr},{mv}",
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for cue in cues:
        text = cue["text"].replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")
        if vertical:
            text = text.upper()
        lines.append(f"Dialogue: 0,{_time(cue['start'])},{_time(cue['end'])},Cap,,0,0,0,,{text}")
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return dest
