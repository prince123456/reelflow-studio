import base64
import json
import logging
import secrets
import uuid
from contextlib import asynccontextmanager
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import config, pipeline, settings_store
from .db import Job, Session, get_job, init_db, update_job
from .schemas import JobRequest, PublishRequest
from .services import tts, visuals

logging.basicConfig(level=logging.INFO)
RUNNING = ("queued", "script", "visuals", "audio", "rendering", "uploading")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    with Session.begin() as s:  # jobs cannot survive a restart
        for job in s.query(Job).filter(Job.status.in_(RUNNING)):
            job.status = "failed"
            job.error = "Interrupted by a server restart. Check your pages before publishing again."
    pipeline.start_worker()
    yield


app = FastAPI(title="ReelFlow Studio", lifespan=lifespan)


@app.middleware("http")
async def guard(request: Request, call_next):
    # Block cross-site writes from other pages open in the same browser.
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD", "OPTIONS") and origin:
        if urlparse(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "Cross-origin request refused"}, 403)
    if config.APP_PASSWORD and request.url.path != "/api/health":
        expected = "Basic " + base64.b64encode(f"admin:{config.APP_PASSWORD}".encode()).decode()
        if not secrets.compare_digest(request.headers.get("authorization", "").encode(), expected.encode()):
            return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="ReelFlow"'})
    return await call_next(request)


app.add_middleware(TrustedHostMiddleware, allowed_hosts=config.ALLOWED_HOSTS)


def job_dict(job: Job) -> dict:
    final = config.RENDERS / job.id / "final.mp4"
    ready = job.duration is not None and final.exists()
    return {
        "id": job.id, "created_at": job.created_at.isoformat() + "Z", "status": job.status,
        "message": job.message, "progress": job.progress, "error": job.error, "request": job.request,
        "script": job.script, "duration": job.duration, "results": job.results or {},
        "warnings": job.warnings or [], "video_url": f"/api/jobs/{job.id}/video" if ready else None,
    }


def require_job(job_id: str) -> Job:
    job = get_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return job


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/voices")
def voices():
    return tts.voices()


@app.post("/api/jobs", status_code=201)
def create_job(req: JobRequest):
    if req.auto_publish and not req.platforms:
        raise HTTPException(422, "Pick at least one platform to auto-publish.")
    job_id = uuid.uuid4().hex
    with Session.begin() as s:
        s.add(Job(id=job_id, request=req.model_dump()))
    pipeline.tasks.put({"kind": "render", "job_id": job_id})
    return job_dict(require_job(job_id))


@app.get("/api/jobs")
def list_jobs():
    with Session() as s:
        return [job_dict(j) for j in s.query(Job).order_by(Job.created_at.desc()).limit(30)]


@app.get("/api/jobs/{job_id}")
def read_job(job_id: str):
    return job_dict(require_job(job_id))


@app.get("/api/jobs/{job_id}/video")
def job_video(job_id: str):
    require_job(job_id)  # only known ids reach the filesystem
    path = config.RENDERS / job_id / "final.mp4"
    if not path.exists():
        raise HTTPException(404, "Video not ready")
    return FileResponse(path, media_type="video/mp4")


@app.post("/api/jobs/{job_id}/publish")
def publish_job(job_id: str, req: PublishRequest):
    job = require_job(job_id)
    if job.status in RUNNING:
        raise HTTPException(409, "This job is still running.")
    if job.duration is None or not (config.RENDERS / job_id / "final.mp4").exists():
        raise HTTPException(409, "This job has no rendered video.")
    update_job(job_id, status="queued", message="Waiting to publish", error="")
    pipeline.tasks.put({"kind": "publish", "job_id": job_id, **req.model_dump()})
    return job_dict(require_job(job_id))


@app.delete("/api/jobs/{job_id}", status_code=204)
def delete_job(job_id: str):
    job = require_job(job_id)
    if job.status in RUNNING:
        raise HTTPException(409, "This job is still running.")
    pipeline.delete_files(job_id)
    with Session.begin() as s:
        s.delete(s.get(Job, job_id))


@app.get("/api/settings")
def read_settings():
    cfg = settings_store.load()
    return {
        "values": settings_store.public(),
        "secrets": sorted(settings_store.SECRETS),
        "default_models": settings_store.DEFAULT_MODELS,
        "default_workflow": settings_store.DEFAULT_WORKFLOW,
        "platforms": {p: not settings_store.missing_for(p, cfg) for p in ("youtube", "instagram", "facebook")},
    }


@app.put("/api/settings")
def write_settings(values: dict[str, str]):
    choices = {
        "llm_provider": ("openrouter", "groq", "gemini", "openai", "anthropic", "custom"),
        "logo_position": ("top-left", "top-right", "bottom-left", "bottom-right"),
        "caption_engine": ("whisper", "tts", "none"),
        "whisper_model": ("tiny", "base", "small", "medium"),
        "yt_privacy": ("public", "unlisted", "private"),
        "ai_disclosure": ("true", "false"),
    }
    for key, allowed in choices.items():
        if key in values and values[key] not in allowed:
            raise HTTPException(422, f"{key} must be one of {', '.join(allowed)}")
    for key, low, high in (("logo_opacity", 10, 100), ("logo_scale", 3, 50)):
        if key in values and not (values[key].isdigit() and low <= int(values[key]) <= high):
            raise HTTPException(422, f"{key} must be between {low} and {high}")
    for key in ("llm_base_url", "comfyui_url", "r2_endpoint", "r2_public_url"):
        if values.get(key) and not values[key].startswith(("http://", "https://")):
            raise HTTPException(422, f"{key} must start with http:// or https://")
    if values.get("comfyui_workflow"):
        try:
            json.loads(values["comfyui_workflow"])
        except ValueError as exc:
            raise HTTPException(422, f"ComfyUI workflow is not valid JSON: {exc}") from None
    values.pop("logo_file", None)  # only set through the upload endpoint
    settings_store.save(values)
    return read_settings()


@app.post("/api/settings/test-comfyui")
def test_comfyui(body: dict[str, str]):
    ok = visuals.comfy_reachable(body.get("url", ""))
    return {"ok": ok, "message": "Connected to ComfyUI" if ok else "Could not reach ComfyUI at that URL"}


@app.post("/api/settings/logo")
async def upload_logo(file: UploadFile):
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, "Logo must be 5 MB or smaller")
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise HTTPException(415, "Logo must be a PNG file")
    (config.UPLOADS / "logo.png").write_bytes(data)
    settings_store.save({"logo_file": "logo.png"})
    return {"ok": True}


@app.get("/api/settings/logo")
def read_logo():
    path = config.UPLOADS / "logo.png"
    if not path.exists():
        raise HTTPException(404, "No logo")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.delete("/api/settings/logo", status_code=204)
def delete_logo():
    (config.UPLOADS / "logo.png").unlink(missing_ok=True)
    settings_store.save({"logo_file": ""})


@app.get("/{path:path}", include_in_schema=False)
def frontend(path: str):
    root = config.FRONTEND_DIST.resolve()
    if path.startswith("api/") or not root.exists():
        raise HTTPException(404, "Not found. In development, open the Vite server on port 5173.")
    target = (root / path).resolve()
    if path and target.is_file() and target.is_relative_to(root):
        return FileResponse(target)
    return FileResponse(root / "index.html")
