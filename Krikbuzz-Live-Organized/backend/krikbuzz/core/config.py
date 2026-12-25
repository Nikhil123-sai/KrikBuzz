"""Local defaults are safe for a single-process demo; production uses a persistent volume."""
import os
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[3]
# Only the actual project directory is read; process environment takes precedence.
load_dotenv(PROJECT_ROOT / ".env", override=False)

VERCEL = os.getenv("VERCEL") == "1"
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
# On a serverless deployment, a socket keeps the simulator active. A dedicated
# worker can be used for true all-hours delivery independently of fan traffic.
ON_DEMAND = os.getenv("MATCH_ON_DEMAND", "true" if VERCEL else "false").lower() == "true"

DATA_DIR = Path(os.getenv("DATA_DIR", str(PROJECT_ROOT / "data")))
if not DATA_DIR.is_absolute(): DATA_DIR = PROJECT_ROOT / DATA_DIR
DB_PATH = DATA_DIR / "krikbuzz.sqlite3"
BALL_INTERVAL = float(os.getenv("BALL_INTERVAL", "2.5"))
MAX_OVERS = int(os.getenv("MAX_OVERS", "6"))
AI_API_KEY = os.getenv("AI_API_KEY", "")
AI_BASE_URL = os.getenv("AI_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
AI_MODEL = os.getenv("AI_MODEL", "llama-3.1-8b-instant")
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "").strip().lower()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
ADMIN_NAME = os.getenv("ADMIN_NAME", "Match operator")
SIMULATOR_ENABLED = os.getenv("SIMULATOR_ENABLED", "true").lower() == "true"
FRONTEND = PROJECT_ROOT / "frontend"
REDIS_URL = os.getenv("REDIS_URL", "")
POLL_INTERVAL = 0.2 if DATABASE_URL else 0.04
PUSH_PUBLIC_KEY = os.getenv("PUSH_PUBLIC_KEY", "")
PUSH_PRIVATE_KEY = os.getenv("PUSH_PRIVATE_KEY", "")
PUSH_SUBJECT = os.getenv("PUSH_SUBJECT", "")


if not 0 < BALL_INTERVAL <= 3:
    raise ValueError("BALL_INTERVAL must be greater than zero and at most 3 seconds")
if not 1 <= MAX_OVERS <= 50:
    raise ValueError("MAX_OVERS must be 1–50")
