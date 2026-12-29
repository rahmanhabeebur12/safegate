"""Settings, read from the environment or the project's .env file."""
import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR.parent / ".env")

# An absolute DB_PATH replaces BACKEND_DIR; a relative one is placed under it.
DB_PATH = BACKEND_DIR / os.environ.get("DB_PATH", "data/safegate.db")
