import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False, interpolate=False)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
TMDB_TOKEN = os.getenv("TMDB_TOKEN", "").strip()
TMDB_KEY = os.getenv("TMDB_KEY", "").strip()
JAMENDO_ID = os.getenv("JAMENDO_ID", "").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()

TMDB_URL = 'https://api.themoviedb.org/3'
JAMENDO_URL = 'https://api.jamendo.com/v3.0'
