"""FastAPI entry point.

Run (from backend/):   uvicorn app.main:app --reload
Docs:                  http://localhost:8000/docs
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .api import auth, documents, insights, quizzes, topics
from .config import PROJECT_ROOT, settings
from .database import init_db
from .providers.embeddings import get_embedder
from .providers.llm import provider_name

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("gapfinder")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    if settings.jwt_secret.startswith("dev-only"):
        log.warning("Using the default JWT secret. Set JWT_SECRET in .env before deploying.")
    log.info("AI mode: %s | embeddings: %s", provider_name(), get_embedder().name)
    yield


app = FastAPI(title="GapFinder AI", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for r in (auth.router, documents.router, topics.router, quizzes.router, insights.router):
    app.include_router(r)


@app.get("/api/system/status", tags=["system"])
def status():
    return {
        "ok": True,
        "llm": provider_name(),
        "embedder": get_embedder().name,
        "demo_login": {"email": settings.demo_email, "password": settings.demo_password},
    }


# Serve the built React app (frontend/dist) so the whole thing can run as one process.
_dist = PROJECT_ROOT / "frontend" / "dist"
if _dist.exists():
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Not found")
        file = (_dist / path).resolve()
        # Only serve files that really live inside dist/ (blocks ../ traversal).
        if path and file.is_file() and file.is_relative_to(_dist.resolve()):
            return FileResponse(file)
        return FileResponse(_dist / "index.html")
