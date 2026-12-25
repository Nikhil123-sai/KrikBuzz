"""Vercel's FastAPI entry point; local Uvicorn uses the same app."""
from backend.krikbuzz.main import app

__all__ = ["app"]
