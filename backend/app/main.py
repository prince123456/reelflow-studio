import json
import logging
import uuid
from contextlib import asynccontextmanager
from urllib.parse import urlparse

from fastapi import APIRouter, Cookie, Depends, FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import auth, config, pipeline, settings_store
from .auth import current_user
from .db import Job, Logo, Session, User, get_job, init_db, update_job
from .schemas import JobRequest, PublishRequest
from .services import net, tts, visuals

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
    return await call_next(request)


app.add_middleware(TrustedHostMiddleware, allowed_hosts=config.ALLOWED_HOSTS)


def job_dict(job: Job) -> dict:
    final = config.RENDERS / job.id / "final.mp4"
    ready = job.duration is not None and final.exists()
    expired = job.duration is not None and not ready  # small hosts wipe rendered files
    return {
        "id": job.id, "created_at": job.created_at.isoformat() + "Z", "status": job.status,
        "message": job.message, "progress": job.progress, "error": job.error, "request": job.request,
        "script": job.script, "duration": job.duration, "results": job.results or {},
        "warnings": job.warnings or [], "video_url": f"/api/jobs/{job.id}/video" if ready else None,
        "video_expired": expired,
    }


def require_job(job_id: str, user: User) -> Job:
    job = get_job(job_id)
    if not job or job.user_id != user.id:
        raise HTTPException(404, "Job not found")
    return job


@app.get("/api/health")
def health():
    return {"ok": True}


@app.post("/api/auth/register", status_code=201)
def register(creds: auth.Credentials, request: Request, response: Response):
    user = auth.register(creds)
    auth.start_session(user.id, request, response)
    return {"email": user.email}


@app.post("/api/auth/login")
def login(creds: auth.Credentials, request: Request, response: Response):
    user = auth.login(creds)
    auth.start_session(user.id, request, response)
    return {"email": user.email}


@app.post("/api/auth/logout", status_code=204)
def logout(response: Response, reelflow_session: str | None = Cookie(None)):
    auth.logout(reelflow_session)
    response.delete_cookie(auth.COOKIE)


# Everything below needs a logged-in user.
api = APIRouter(prefix="/api", dependencies=[Depends(current_user)])


@api.get("/auth/me")
def me(user: User = Depends(current_user)):
    return {"email": user.email}


@api.get("/voices")
def voices():
    return tts.voices()


def check_queue(user: User) -> None:
    with Session() as s:
        active = s.query(Job).filter(Job.user_id == user.id, Job.status.in_(RUNNING)).count()
    if active >= config.MAX_ACTIVE_JOBS:
        raise HTTPException(429, f"You already have {active} videos in progress. Wait for one to finish.")


@api.post("/jobs", status_code=201)
def create_job(req: JobRequest, user: User = Depends(current_user)):
    if req.auto_publish and not req.platforms:
        raise HTTPException(422, "Pick at least one platform to auto-publish.")
    job_id = uuid.uuid4().hex
    check_queue(user)
    with Session.begin() as s:
        s.add(Job(id=job_id, user_id=user.id, request=req.model_dump()))
    pipeline.tasks.put({"kind": "render", "job_id": job_id})
    return job_dict(require_job(job_id, user))


@api.get("/jobs")
def list_jobs(user: User = Depends(current_user)):
    with Session() as s:
        return [job_dict(j) for j in s.query(Job).filter(Job.user_id == user.id).order_by(Job.created_at.desc()).limit(30)]


@api.get("/jobs/{job_id}")
def read_job(job_id: str, user: User = Depends(current_user)):
    return job_dict(require_job(job_id, user))


@api.get("/jobs/{job_id}/video")
def job_video(job_id: str, user: User = Depends(current_user)):
    require_job(job_id, user)  # only known ids reach the filesystem
    path = config.RENDERS / job_id / "final.mp4"
    if not path.exists():
        raise HTTPException(404, "Video not ready")
    return FileResponse(path, media_type="video/mp4")


@api.post("/jobs/{job_id}/publish")
def publish_job(job_id: str, req: PublishRequest, user: User = Depends(current_user)):
    job = require_job(job_id, user)
    if job.status in RUNNING:
        raise HTTPException(409, "This job is still running.")
    if job.duration is None or not (config.RENDERS / job_id / "final.mp4").exists():
        raise HTTPException(409, "The rendered video is no longer on the server. Generate it again.")
    check_queue(user)
    update_job(job_id, status="queued", message="Waiting to publish", error="")
    pipeline.tasks.put({"kind": "publish", "job_id": job_id, **req.model_dump()})
    return job_dict(require_job(job_id, user))


@api.delete("/jobs/{job_id}", status_code=204)
def delete_job(job_id: str, user: User = Depends(current_user)):
    job = require_job(job_id, user)
    if job.status in RUNNING:
        raise HTTPException(409, "This job is still running.")
    pipeline.delete_files(job_id)
    with Session.begin() as s:
        s.delete(s.get(Job, job_id))


@api.get("/settings")
def read_settings(user: User = Depends(current_user)):
    cfg = settings_store.load(user.id)
    return {
        "values": settings_store.public(user.id),
        "default_models": settings_store.DEFAULT_MODELS,
        "default_workflow": settings_store.DEFAULT_WORKFLOW,
        "platforms": {p: not settings_store.missing_for(p, cfg) for p in ("youtube", "instagram", "facebook")},
    }


@api.put("/settings")
def write_settings(values: dict[str, str], user: User = Depends(current_user)):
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
        if values.get(key):
            try:
                net.check_url(values[key])
            except ValueError as exc:
                raise HTTPException(422, f"{key}: {exc}") from None
    if values.get("comfyui_workflow"):
        try:
            json.loads(values["comfyui_workflow"])
        except ValueError as exc:
            raise HTTPException(422, f"ComfyUI workflow is not valid JSON: {exc}") from None
    values.pop("logo_file", None)  # only set through the upload endpoint
    settings_store.save(user.id, values)
    return read_settings(user)


@api.post("/settings/test-comfyui")
def test_comfyui(body: dict[str, str]):
    ok = visuals.comfy_reachable(body.get("url", ""))
    return {"ok": ok, "message": "Connected to ComfyUI" if ok else "Could not reach ComfyUI at that URL"}


@api.post("/settings/logo")
async def upload_logo(file: UploadFile, user: User = Depends(current_user)):
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, "Logo must be 5 MB or smaller")
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise HTTPException(415, "Logo must be a PNG file")
    with Session.begin() as s:
        s.merge(Logo(user_id=user.id, png=data))
    settings_store.save(user.id, {"logo_file": "logo.png"})
    return {"ok": True}


@api.get("/settings/logo")
def read_logo(user: User = Depends(current_user)):
    with Session() as s:
        logo = s.get(Logo, user.id)
    if not logo:
        raise HTTPException(404, "No logo")
    return Response(logo.png, media_type="image/png", headers={"Cache-Control": "no-store"})


@api.delete("/settings/logo", status_code=204)
def delete_logo(user: User = Depends(current_user)):
    with Session.begin() as s:
        s.query(Logo).filter(Logo.user_id == user.id).delete()
    settings_store.save(user.id, {"logo_file": ""})


app.include_router(api)


@app.get("/{path:path}", include_in_schema=False)
def frontend(path: str):
    root = config.FRONTEND_DIST.resolve()
    if path.startswith("api/") or not root.exists():
        raise HTTPException(404, "Not found. In development, open the Vite server on port 5173.")
    target = (root / path).resolve()
    if path and target.is_file() and target.is_relative_to(root):
        return FileResponse(target)
    return FileResponse(root / "index.html")
