"""FastAPI application factory."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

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


def create_app() -> FastAPI:
    settings = get_settings()
    settings.check_production()
    app = FastAPI(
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
