"""Script -> visuals -> audio -> render -> publish, run by a single background worker."""
import logging
import queue
import shutil
import threading
from pathlib import Path

from . import settings_store
from .config import FPS, LITE_MODE, RENDERS, SIZES
from .db import get_job, update_job
from .publisher import logo_options, publish
from .schemas import JobRequest
from .services import captions, ffmpeg, llm, tts, visuals

log = logging.getLogger("reelflow")
tasks: queue.Queue = queue.Queue()


def render_job(job_id: str) -> None:
    job = get_job(job_id)
    cfg = settings_store.load(job.user_id)
    req = JobRequest.model_validate(job.request)
    size = SIZES[req.format]
    workdir = RENDERS / job_id
    workdir.mkdir(parents=True, exist_ok=True)

    def step(status: str, progress: float, message: str = "") -> None:
        update_job(job_id, status=status, progress=progress, message=message)

    step("script", 5, "Writing the script")
    source = visuals.choose_source(req.visual_source, cfg)  # fail before spending LLM quota
    script = llm.generate(req, cfg)
    update_job(job_id, script=script.model_dump())
    total = len(script.scenes)

    assets, used = [], set()
    for i, scene in enumerate(script.scenes):
        step("visuals", 10 + 30 * i / total, f"Scene {i + 1} of {total} ({source})")
        assets.append(visuals.fetch(source, cfg, scene, size, workdir, i, used))

    frames, wavs, timings = [], [], []
    for i, scene in enumerate(script.scenes):
        step("audio", 40 + 20 * i / total, f"Voiceover {i + 1} of {total}")
        mp3 = workdir / f"voice_{i:03}.mp3"
        words = tts.synthesize(scene.narration, req.voice, mp3)
        spoken = ffmpeg.probe_duration(mp3)
        count = ffmpeg.scene_frames(spoken)
        wav = workdir / f"voice_{i:03}.wav"
        ffmpeg.scene_audio(mp3, wav, count)
        frames.append(count)
        wavs.append(wav)
        timings.append(words or captions.estimate_words(scene.narration, spoken))

    clips = []
    for i, (asset, count) in enumerate(zip(assets, frames)):
        step("rendering", 60 + 20 * i / total, f"Clip {i + 1} of {total}")
        clip = workdir / f"clip_{i:03}.mp4"
        ffmpeg.scene_clip(asset, clip, size, count, i)
        clips.append(clip)

    step("rendering", 82, "Joining scenes")
    video, voice = workdir / "video.mp4", workdir / "voice.wav"
    ffmpeg.concat(clips, video)
    ffmpeg.concat(wavs, voice)

    subs = None
    warnings = []
    if cfg["caption_engine"] != "none":
        words, offset = [], 0.0
        for scene_words, count in zip(timings, frames):
            words += [{**w, "start": w["start"] + offset, "end": w["end"] + offset} for w in scene_words]
            offset += count / FPS
        if cfg["caption_engine"] == "whisper" and LITE_MODE:
            warnings.append("Whisper needs more memory than this server has; captions use voiceover timings.")
        elif cfg["caption_engine"] == "whisper":
            step("rendering", 85, "Transcribing captions")
            try:
                words = captions.whisper_words(voice, cfg["whisper_model"], req.voice.split("-")[0])
            except Exception as exc:
                log.warning("Whisper failed: %s", exc)
                warnings.append("Whisper was unavailable; captions use voiceover timings instead.")
        subs = captions.write_ass(words, req.format == "9:16", workdir / "subs.ass")
        if req.format == "16:9":
            captions.write_ass(words, True, workdir / "subs_ig.ass")

    step("rendering", 90, "Burning captions and watermark")
    final = workdir / "final.mp4"
    ffmpeg.finalize(video, voice, subs, final, size, **logo_options(cfg, job.user_id, workdir))
    duration = ffmpeg.probe_duration(final)
    update_job(job_id, duration=duration, warnings=warnings, progress=95)

    # Keep what publishing (including later) needs; drop per-scene files.
    for pattern in ("visual_*", "voice_*", "clip_*", "*.txt"):
        for path in workdir.glob(pattern):
            path.unlink(missing_ok=True)


def handle(task: dict) -> None:
    job_id = task["job_id"]
    try:
        if task["kind"] == "render":
            render_job(job_id)
            req = get_job(job_id).request
            platforms, ig_mode = req["platforms"] if req["auto_publish"] else [], req["instagram_16x9"]
        else:
            platforms, ig_mode = task["platforms"], task["instagram_16x9"]
        if platforms:
            update_job(job_id, status="uploading", progress=95, message="Uploading")
            publish(job_id, RENDERS / job_id, platforms, ig_mode)
        results = get_job(job_id).results or {}
        failed = [p for p, r in results.items() if r["status"] == "failed"]
        update_job(job_id, status="done", progress=100,
                   message=f"Finished; publishing failed for: {', '.join(failed)}" if failed else "Finished")
    except Exception as exc:
        log.exception("Job %s failed", job_id)
        update_job(job_id, status="failed", error=str(exc)[:1500])


def _worker() -> None:
    while True:
        handle(tasks.get())
        tasks.task_done()


def start_worker() -> None:
    threading.Thread(target=_worker, daemon=True, name="reelflow-worker").start()


def delete_files(job_id: str) -> None:
    path: Path = RENDERS / job_id
    shutil.rmtree(path, ignore_errors=True)
