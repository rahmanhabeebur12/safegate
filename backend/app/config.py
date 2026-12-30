"""Settings, read from the environment or the project's .env file."""
import os
from pathlib import Path

from dotenv import load_dotenv

from app import public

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


def admin_password() -> str:
    """Empty means the admin board is disabled."""
    password = os.environ.get("ADMIN_PASSWORD", "")
    return password if password.strip() else ""


def gemini_agent():
    """Gemini, or None if there is no key. Always None in public mode."""
    if public.on():
        return None
    from app.agent.gemini import GeminiAgent
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    return GeminiAgent(key, os.environ.get("GEMINI_MODEL", "").strip() or "gemini-3.1-flash-lite") if key else None


def make_agent():
    """The agent chosen in .env, or the labelled offline one if Gemini has no key."""
    from app.agent.ollama import OllamaAgent
    from app.agent.scripted import ScriptedAgent
    choice = "scripted" if public.on() else os.environ.get("AGENT", "gemini").strip().lower()
    if choice == "ollama":
        agent = OllamaAgent()
        agent.status()  # finds the model; if Ollama is off, the page says so
        return agent
    return (gemini_agent() if choice == "gemini" else None) or ScriptedAgent()
