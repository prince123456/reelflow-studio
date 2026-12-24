import os
import sys
import tempfile
from pathlib import Path

os.environ["STORAGE_DIR"] = tempfile.mkdtemp(prefix="reelflow-test-")
os.environ["ALLOWED_HOSTS"] = "testserver,localhost"
os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", "")
for name in ("RENDER", "APP_SECRET", "BLOCK_PRIVATE_URLS", "LITE_MODE"):
    os.environ.pop(name, None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
