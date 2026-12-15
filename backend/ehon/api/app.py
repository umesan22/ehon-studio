"""FastAPI application factory."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ehon import __version__
from ehon.api import AppState, routes_books, routes_jobs, routes_reading, routes_system
from ehon.config import Settings
from ehon.models.factory import get_engines
from ehon.pipeline.jobs import JobManager
from ehon.storage.books import BookStore

# Vite dev server for the frontend, and the packaged desktop app's page (desktop/src/protocol.ts).
ALLOWED_ORIGINS = ["http://localhost:5173", "app://ehon"]


def create_app(settings: Settings | None = None) -> FastAPI:
    """The app. ``settings`` come from EHON_* environment variables when None."""
    if settings is None:
        settings = Settings()
    app = FastAPI(title="ehon", version=__version__)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    # Making the engines loads no model; each model is loaded on first use.
    app.state.ehon = AppState(
        settings=settings,
        store=BookStore(settings.data_dir),
        engines=get_engines(settings),
        jobs=JobManager(),
    )
    for module in (routes_books, routes_jobs, routes_reading, routes_system):
        app.include_router(module.router)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    return app
