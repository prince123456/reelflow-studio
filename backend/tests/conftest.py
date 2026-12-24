import os
import sys
import tempfile
from pathlib import Path

os.environ["STORAGE_DIR"] = tempfile.mkdtemp(prefix="reelflow-test-")
os.environ["ALLOWED_HOSTS"] = "testserver,localhost"
os.environ.pop("DATABASE_URL", None)
os.environ.pop("APP_PASSWORD", None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
