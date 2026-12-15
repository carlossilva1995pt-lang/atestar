"""Entry point for Vercel, which looks for `app` in this file."""
from backend.app import default_app

app = default_app()
