"""Entry point for the hosted site. Render and Vercel both load `app` from here."""
from backend.app import default_app

app = default_app()
