"""Use School configuration first. Keep existing repository installations working."""
from pathlib import Path

SCHOOL_DIR = Path(__file__).resolve().parent.parent
# A standalone installation must never pick up an unrelated parent .env.
IN_REPOSITORY = (SCHOOL_DIR.parent / "test_api.py").is_file() and (SCHOOL_DIR.parent / "requirements.txt").is_file()
PROJECT_DIR = SCHOOL_DIR.parent if IN_REPOSITORY else SCHOOL_DIR
ENV_FILE = SCHOOL_DIR / ".env"
if IN_REPOSITORY and not ENV_FILE.exists():
    ENV_FILE = PROJECT_DIR / ".env"
