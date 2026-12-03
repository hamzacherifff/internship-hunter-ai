"""FastAPI application factory."""

from __future__ import annotations

import logging
import threading
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from hunter_ai import __version__
from hunter_ai.api.routes import router
from hunter_ai.core.settings import get_settings

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    # The API only returns JSON: nothing may be loaded or executed from its responses.
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
}


log = logging.getLogger("hunter_ai")


def _warm() -> None:
    from sqlalchemy.orm import Session

    from hunter_ai.db.session import get_engine
    from hunter_ai.services import warm_caches

    try:
        with Session(get_engine()) as db:
            log.info("text caches warmed for %d postings", warm_caches(db))
    except Exception:  # the API works without it, only the first request is slower
        log.exception("cache warm-up failed")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    # In a background thread: the API answers (health checks included) while it runs.
    if get_settings().warm_caches:
        threading.Thread(target=_warm, name="warm-caches", daemon=True).start()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    settings.check_production()
    app = FastAPI(
        lifespan=lifespan,
        title="Internship Hunter AI",
        version=__version__,
        # Interactive docs only outside production (smaller attack surface).
        docs_url=None if settings.env == "production" else "/api/docs",
        redoc_url=None,
        openapi_url=None if settings.env == "production" else "/api/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token"],
    )

    @app.middleware("http")
    async def security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        for key, value in SECURITY_HEADERS.items():
            if request.url.path.startswith("/api/docs") and key == "Content-Security-Policy":
                continue  # Swagger UI needs its own scripts (development only)
            response.headers.setdefault(key, value)
        if settings.cookie_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    app.include_router(router)
    return app
