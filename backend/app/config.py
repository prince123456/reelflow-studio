import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STORAGE = Path(os.getenv("STORAGE_DIR", ROOT / "storage")).resolve()
UPLOADS = STORAGE / "uploads"
RENDERS = STORAGE / "renders"
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{STORAGE / 'reelflow.db'}")
FRONTEND_DIST = Path(os.getenv("FRONTEND_DIST", ROOT / "frontend" / "dist"))

APP_PASSWORD = os.getenv("APP_PASSWORD", "")
# Small free hosts (Render free: 512 MB RAM, 0.1 CPU) get a lighter render: 720p, one thread, no Whisper.
LITE_MODE = os.getenv("LITE_MODE", "").lower() in ("1", "true", "yes")
ON_RENDER = os.getenv("RENDER") == "true"
if ON_RENDER and not APP_PASSWORD:
    raise RuntimeError("Set APP_PASSWORD: this service is on the public internet.")

ALLOWED_HOSTS = [h.strip() for h in os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]
if os.getenv("RENDER_EXTERNAL_HOSTNAME"):
    ALLOWED_HOSTS.append(os.environ["RENDER_EXTERNAL_HOSTNAME"])
GRAPH_VERSION = os.getenv("META_GRAPH_VERSION", "v27.0")

FPS = 24 if LITE_MODE else 30
SIZES = ({"9:16": (720, 1280), "16:9": (1280, 720)} if LITE_MODE
         else {"9:16": (1080, 1920), "16:9": (1920, 1080)})

for _d in (UPLOADS, RENDERS):
    _d.mkdir(parents=True, exist_ok=True)
