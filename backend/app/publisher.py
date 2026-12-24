"""Publish one rendered job to the chosen platforms. One failure never stops the others."""
from pathlib import Path

from . import settings_store
from .config import SIZES
from .db import Logo, Session, get_job, update_job
from .schemas import Script
from .services import ffmpeg, meta, r2, youtube

NAMES = {"youtube": "YouTube", "instagram": "Instagram", "facebook": "Facebook"}


def social_caption(script: Script, max_tags: int) -> str:
    text = script.caption or script.description or script.title
    return f"{text}\n\n{' '.join(script.hashtags[:max_tags])}".strip()


def publish(job_id: str, workdir: Path, platforms: list[str], instagram_16x9: str) -> None:
    job = get_job(job_id)
    cfg = settings_store.load(job.user_id)
    script = Script.model_validate(job.script)
    vertical = job.request["format"] == "9:16"
    results = dict(job.results or {})
    hosted: dict[Path, tuple[str, str]] = {}  # file -> (key, url)
    keep: set[Path] = set()  # Meta may still be fetching these

    def host(path: Path) -> str:
        if path not in hosted:
            hosted[path] = r2.upload(path, cfg)
        return hosted[path][1]

    def record(platform: str, status: str, url: str = "", detail: str = "") -> None:
        results[platform] = {"status": status, "url": url, "detail": detail}
        update_job(job_id, results=dict(results))

    for platform in dict.fromkeys(platforms):
        if results.get(platform, {}).get("status") == "published":
            continue  # never post the same job twice
        missing = settings_store.missing_for(platform, cfg)
        if missing:
            record(platform, "failed", detail=f"Missing settings: {', '.join(missing)}")
            continue
        update_job(job_id, message=f"Publishing to {NAMES[platform]}")
        file = workdir / "final.mp4"
        try:
            if platform == "youtube":
                url, note = youtube.upload(cfg, file, script, vertical)
                record(platform, "published", url, note)
            elif platform == "instagram":
                if not vertical:
                    if instagram_16x9 == "skip":
                        record(platform, "skipped", detail="16:9 video not sent to Instagram Reels.")
                        continue
                    file = workdir / "instagram.mp4"
                    if not file.exists():
                        partial = workdir / "instagram.part.mp4"
                        ffmpeg.finalize(workdir / "video.mp4", workdir / "voice.wav",
                                        workdir / "subs_ig.ass" if (workdir / "subs_ig.ass").exists() else None,
                                        partial, SIZES["9:16"], crop_from_wide=True, **logo_options(cfg, job.user_id, workdir))
                        partial.replace(file)
                video_url = host(file)
                keep.add(file)
                url = meta.instagram_reel(cfg, video_url, social_caption(script, 5))
                keep.discard(file)
                record(platform, "published", url)
            else:
                video_url = host(file)
                keep.add(file)
                as_reel = vertical and 3 <= (job.duration or 0) <= 90
                url, finished = meta.facebook_video(cfg, video_url, script.title, social_caption(script, 10), as_reel)
                if finished:
                    keep.discard(file)
                note = "" if finished else "Submitted; Facebook is still processing it."
                if vertical and not as_reel:
                    note = (note + " Posted as a Page video: Reels must be 3-90 s.").strip()
                record(platform, "published", url, note)
        except Exception as exc:
            record(platform, "failed", detail=str(exc)[:600])

    for path, (key, _) in hosted.items():
        # Another platform sharing the same file may still need it.
        if path not in keep:
            try:
                r2.delete(key, cfg)
            except Exception:
                pass  # a lifecycle rule on the bucket is the backstop (see README)


def logo_options(cfg: dict, user_id: str, workdir: Path) -> dict:
    path = None
    with Session() as s:
        logo = s.get(Logo, user_id) if cfg["logo_file"] else None
    if logo:
        path = workdir / "logo.png"
        path.write_bytes(logo.png)
    return {"logo": path, "position": cfg["logo_position"],
            "opacity": int(cfg["logo_opacity"]), "scale": int(cfg["logo_scale"])}
