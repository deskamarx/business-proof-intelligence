"""Business Proof Intelligence — local FastAPI application.

Binds to 127.0.0.1 by default.  The React frontend is served from
``frontend/dist`` when a production build is present; during development Vite
proxies ``/api`` to this server.
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api import (
    backups, dashboard, evidence, exports, imports, processing, reconciliation,
    records, search, settings as settings_api, system, verification,
)
from app.config import settings
from app.core.logging import get_logger
from app.database.migrations import run_migrations
from app.services.jobs import recover_stale_jobs, worker_manager

logger = get_logger(__name__)

DESCRIPTION = (
    "Local-first business evidence intelligence. Every extracted record is linked "
    "to a permanent Proof ID. Nothing leaves this computer unless cloud AI is "
    "explicitly enabled and consented to per image."
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.ensure_directories()
    result = run_migrations()
    logger.info("Database ready: %s", result)
    try:
        recover = recover_stale_jobs()
        logger.info("Recovery: %s", recover)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("Stale job recovery failed: %s", exc)
    if settings.auto_start_worker and os.environ.get("BPI_DISABLE_WORKER") != "1":
        worker_manager.start()
    yield
    worker_manager.stop(wait=True)


app = FastAPI(
    title=settings.app_name,
    version=__version__,
    description=DESCRIPTION,
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


@app.exception_handler(Exception)
async def unhandled_exception(request: Request, exc: Exception):  # pragma: no cover
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error", "error": str(exc)[:400]})


for router in (
    system.router,
    dashboard.router,
    evidence.router,
    imports.router,
    processing.router,
    records.router,
    verification.router,
    reconciliation.router,
    search.router,
    exports.router,
    backups.router,
    settings_api.router,
):
    app.include_router(router)


@app.get("/api", include_in_schema=False)
def api_root():
    return {
        "name": settings.app_name,
        "version": __version__,
        "docs": "/api/docs",
        "local_only": True,
    }


# ---------------------------------------------------------------- frontend
FRONTEND = Path(settings.frontend_dist)


def _index_response() -> FileResponse | JSONResponse:
    index = FRONTEND / "index.html"
    if index.exists():
        return FileResponse(index, media_type="text/html")
    return JSONResponse(
        status_code=200,
        content={
            "application": settings.app_name,
            "version": __version__,
            "message": (
                "Frontend build not found. Run `npm install && npm run build` in "
                "frontend/, or use the packaged installer."
            ),
            "api": "/api",
            "docs": "/api/docs",
        },
    )


if FRONTEND.exists():
    assets = FRONTEND / "assets"
    if assets.exists():
        app.mount("/assets", StaticFiles(directory=str(assets)), name="assets")

    @app.get("/", include_in_schema=False)
    def index():
        return _index_response()

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith(("api/", "api")):
            return JSONResponse(status_code=404, content={"detail": "Not found"})
        candidate = (FRONTEND / full_path).resolve()
        try:
            candidate.relative_to(FRONTEND.resolve())
        except ValueError:
            return JSONResponse(status_code=404, content={"detail": "Not found"})
        if candidate.is_file():
            return FileResponse(candidate)
        return _index_response()
else:
    @app.get("/", include_in_schema=False)
    def index_no_build():
        return _index_response()


def run() -> None:
    import uvicorn

    settings.ensure_directories()
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=False,
        log_level="debug" if settings.debug else "info",
    )


if __name__ == "__main__":
    run()
