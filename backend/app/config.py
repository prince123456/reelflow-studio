import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STORAGE = Path(os.getenv("STORAGE_DIR", ROOT / "storage")).resolve()
RENDERS = STORAGE / "renders"
DATABASE_URL = os.getenv("DATABASE_URL", "").strip() or f"sqlite:///{STORAGE / 'reelflow-accounts.db'}"
for _prefix in ("postgres://", "postgresql://"):  # hosts hand out these; SQLAlchemy needs the driver name
    if DATABASE_URL.startswith(_prefix):
        DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL.removeprefix(_prefix)
FRONTEND_DIST = Path(os.getenv("FRONTEND_DIST", ROOT / "frontend" / "dist"))

# Small free hosts (Render free: 512 MB RAM, 0.1 CPU) get a lighter render: 720p, one thread, no Whisper.
LITE_MODE = os.getenv("LITE_MODE", "").lower() in ("1", "true", "yes")
ON_RENDER = os.getenv("RENDER") == "true"
if ON_RENDER and DATABASE_URL.startswith("sqlite"):
    raise RuntimeError("Set DATABASE_URL to a Postgres database: Render's free disk is wiped, which would delete accounts.")
# Encrypts users' API keys in the database. Changing it makes saved keys unreadable.
APP_SECRET = os.getenv("APP_SECRET", "")
if ON_RENDER and len(APP_SECRET) < 32:
    raise RuntimeError("Set APP_SECRET to a random value of at least 32 characters.")
if not APP_SECRET:
    _secret_file = STORAGE / "app-secret"
    STORAGE.mkdir(parents=True, exist_ok=True)
    if not _secret_file.exists():
        _secret_file.touch(mode=0o600)
        _secret_file.write_text(secrets.token_hex(32))
    APP_SECRET = _secret_file.read_text()
# Strangers can register on a public server, so their URLs must not reach its private network.
BLOCK_PRIVATE_URLS = ON_RENDER or os.getenv("BLOCK_PRIVATE_URLS", "").lower() in ("1", "true", "yes")
MAX_ACTIVE_JOBS = 2  # per user; one worker serves everyone

ALLOWED_HOSTS = [h.strip() for h in os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]
if os.getenv("RENDER_EXTERNAL_HOSTNAME"):
    ALLOWED_HOSTS.append(os.environ["RENDER_EXTERNAL_HOSTNAME"])
GRAPH_VERSION = os.getenv("META_GRAPH_VERSION", "v27.0")

FPS = 24 if LITE_MODE else 30
SIZES = ({"9:16": (720, 1280), "16:9": (1280, 720)} if LITE_MODE
         else {"9:16": (1080, 1920), "16:9": (1920, 1080)})

RENDERS.mkdir(parents=True, exist_ok=True)
