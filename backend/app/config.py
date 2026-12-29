"""Settings, read from the environment or the project's .env file."""
import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR.parent / ".env")

# An absolute DB_PATH replaces BACKEND_DIR; a relative one is placed under it.
DB_PATH = BACKEND_DIR / os.environ.get("DB_PATH", "data/safegate.db")


def audit_secret() -> bytes:
    """Read on each use, so a missing secret stops tools instead of being ignored."""
    secret = os.environ.get("AUDIT_SECRET", "")
    if len(secret) < 16:
        raise RuntimeError("AUDIT_SECRET is missing or too short; set it in .env")
    return secret.encode()


def make_agent():
    """The agent chosen in .env, or the labelled offline one if there is no key."""
    from app.agent.gemini import GeminiAgent
    from app.agent.scripted import ScriptedAgent
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if os.environ.get("AGENT", "gemini").strip().lower() == "gemini" and key:
        return GeminiAgent(key, os.environ.get("GEMINI_MODEL", "").strip() or "gemini-3.1-flash-lite")
    return ScriptedAgent()
