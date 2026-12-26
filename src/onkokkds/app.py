"""Uygulama fabrikası: ayarlar, veritabanı, oturum, güvenlik başlıkları ve rotalar."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from .config import Settings, validate_settings
from .db import Base, make_engine, make_session_factory
from .ratelimit import RateLimiter
from .security import make_fernet
from .services import CodeVault
from .web import BASE_DIR, LoginRequired, login_required_handler, router


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    validate_settings(settings)

    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)

    app = FastAPI(title="OnkoKKDS", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    app.state.vault = CodeVault(
        hmac_key=settings.code_hmac_key,
        fernet=make_fernet(settings.fernet_key, settings.secret_key),
        ttl_days=settings.access_code_ttl_days,
    )
    app.state.doctor_limiter = RateLimiter(
        settings.login_max_attempts, settings.login_window_seconds
    )
    app.state.patient_limiter = RateLimiter(
        settings.login_max_attempts, settings.login_window_seconds
    )

    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.secret_key,
        session_cookie="okkds_session",
        same_site="lax",
        https_only=settings.environment == "prod",
        max_age=settings.session_max_age_seconds,
    )

    @app.middleware("http")
    async def security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        # Demo aşamasında sayfalar arama motorlarında görünmesin.
        response.headers.setdefault("X-Robots-Tag", "noindex, nofollow")
        return response

    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
    app.include_router(router)
    app.add_exception_handler(LoginRequired, login_required_handler)
    return app
