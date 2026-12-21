"""Vercel entry point: serves the SYNAPSE-X API under /api (the React dashboard calls /api/...)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from fastapi import FastAPI

from synapse_x.api import app as synapse_app

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/api", synapse_app)
