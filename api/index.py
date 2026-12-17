"""Vercel entry point: runs the FastAPI backend as a serverless function under /api."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.main import app  # noqa: E402,F401  (Vercel looks for `app`)
