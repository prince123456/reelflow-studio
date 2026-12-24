"""All FFmpeg/ffprobe work. Commands are argument lists (never a shell)."""
import math
import subprocess
from pathlib import Path

from ..config import FPS, LITE_MODE

PAUSE = 0.25  # breathing room after each scene's narration
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
# FFmpeg sizes its thread pools (and memory) by the host's cores, not the container's share.
THREADS = ["-threads", "1"] if LITE_MODE else []
FILTER_THREADS = ["-filter_threads", "1", "-filter_complex_threads", "1"] if LITE_MODE else []
VIDEO_ARGS = ["-c:v", "libx264", "-preset", "ultrafast" if LITE_MODE else "veryfast", *THREADS, "-pix_fmt", "yuv420p", "-r", str(FPS), "-g", str(FPS * 2)]


def run(args: list[str], cwd: Path | None = None) -> None:
    result = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *FILTER_THREADS, *args],
                            cwd=cwd, capture_output=True, text=True, timeout=3600)
    if result.returncode:
        raise RuntimeError(f"FFmpeg failed: {result.stderr[-800:]}")


def probe_duration(path: Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True, timeout=60, check=True)
    return float(result.stdout.strip())


def scene_frames(audio_seconds: float) -> int:
    return math.ceil((audio_seconds + PAUSE) * FPS)


def scene_audio(source: Path, dest: Path, frames: int) -> None:
    """Pad to exactly the clip length so audio and video never drift."""
    run(["-i", str(source), "-af", "apad", "-t", f"{frames / FPS:.6f}", "-ar", "48000", "-ac", "2", str(dest)])


def scene_clip(visual: Path, dest: Path, size: tuple[int, int], frames: int, index: int = 0) -> None:
    w, h = size
    cover = lambda sw, sh: f"scale={sw}:{sh}:force_original_aspect_ratio=increase,crop={sw}:{sh}"
    if visual.suffix.lower() in IMAGE_EXT:
        # Ken Burns: work at 2x to avoid zoompan jitter; alternate zoom in and out.
        step = 0.14 / max(frames - 1, 1)
        zoom = f"1+{step}*on" if index % 2 == 0 else f"1.14-{step}*on"
        vf = (f"{cover(w * 2, h * 2)},zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
              f":d={frames}:s={w}x{h}:fps={FPS},setsar=1")
        inputs = [*THREADS, "-i", str(visual)]
    else:
        vf = f"{cover(w, h)},fps={FPS},setsar=1"
        inputs = ["-stream_loop", "-1", *THREADS, "-i", str(visual)]
    run([*inputs, "-vf", vf, "-frames:v", str(frames), "-an", *VIDEO_ARGS, "-crf", "18", str(dest)])


def concat(parts: list[Path], dest: Path) -> None:
    listing = dest.with_suffix(".txt")
    listing.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    run(["-f", "concat", "-safe", "0", "-i", listing.name, "-c", "copy", dest.name], cwd=dest.parent)


def logo_xy(position: str, pad: int) -> str:
    x = str(pad) if position.endswith("left") else f"W-w-{pad}"
    y = str(pad) if position.startswith("top") else f"H-h-{pad}"
    return f"{x}:{y}"


def finalize(video: Path, audio: Path, subs: Path | None, dest: Path, size: tuple[int, int],
             logo: Path | None = None, position: str = "top-right", opacity: int = 80,
             scale: int = 15, crop_from_wide: bool = False) -> None:
    """Burn captions, overlay the logo, mux the voiceover. All inputs live in dest's folder."""
    w, h = size
    chain = []
    if crop_from_wide:
        chain.append(f"crop=ih*9/16:ih,scale={w}:{h},setsar=1")
    if subs:
        chain.append(f"ass={subs.name}")  # bare file name: no filter escaping needed
    graph = f"[0:v]{','.join(chain) or 'null'}[base]"
    inputs = [*THREADS, "-i", video.name, "-i", audio.name]
    out = "[base]"
    if logo:
        inputs += ["-i", str(logo)]
        logo_w = max(2, round(w * scale / 100 / 2) * 2)
        pad = round(min(w, h) * 0.04)
        graph += (f";[2:v]scale={logo_w}:-1,format=rgba,colorchannelmixer=aa={opacity / 100:.2f}[lg]"
                  f";[base][lg]overlay={logo_xy(position, pad)}[v]")
        out = "[v]"
    run([*inputs, "-filter_complex", graph, "-map", out, "-map", "1:a",
         *VIDEO_ARGS, "-crf", "21", "-maxrate", "6M", "-bufsize", "12M",
         "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "128k", "-ar", "48000",
         "-shortest", "-movflags", "+faststart", dest.name], cwd=dest.parent)
