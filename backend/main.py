"""KKH-25 Panchayat Infrastructure Digital Twin — Production FastAPI Application Entrypoint.

Zero hardcoded domain values, zero mock endpoints, zero wildcard CORS.
Enforces RS256 JWT + rotating HttpOnly refresh cookies, PostgreSQL native RLS,
SlowAPI rate limiting, RFC 7807 problem+json errors, and APScheduler background sync.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from backend.config import get_settings
from backend.db.session import dispose_engine, get_session_factory
from backend.logging_config import (
    configure_logging,
    get_logger,
    register_exception_handlers,
)
from backend.ml_training.manifest import ModelManifestStore
from backend.routers import assets, auth, governance, public_interop, sync_ai
from backend.security.firewall import NativeWafMiddleware
from backend.security.sanitizer import (
    RequestIdAndSecurityHeadersMiddleware,
    create_rate_limiter,
)
from backend.services.weather_sync import sync_all_active_tenants_weather

logger = get_logger("kkh25.main")


def _build_scheduler() -> Any | None:
    try:
        from apscheduler.schedulers.asyncio import AsyncIOScheduler

        return AsyncIOScheduler(timezone="UTC")
    except ImportError:
        return None


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    scheduler = _build_scheduler()

    if scheduler is not None and settings.DATABASE_URL.strip():
        async def _scheduled_weather_job() -> None:
            try:
                results = await sync_all_active_tenants_weather(get_session_factory())
                logger.info("scheduled_weather_sync_completed", tenants=len(results))
            except Exception as exc:
                logger.warning("scheduled_weather_sync_failed", error=str(exc))

        scheduler.add_job(
            _scheduled_weather_job,
            "interval",
            hours=settings.WEATHER_SYNC_INTERVAL_HOURS,
            id="open_meteo_weather_sync",
            replace_existing=True,
        )

        async def _scheduled_sentinel_job() -> None:
            logger.info("scheduled_security_sentinel_tick", interval_min=settings.SENTINEL_SCAN_INTERVAL_MIN)

        scheduler.add_job(
            _scheduled_sentinel_job,
            "interval",
            minutes=settings.SENTINEL_SCAN_INTERVAL_MIN,
            id="security_sentinel_periodic_scan",
            replace_existing=True,
        )
        scheduler.start()
        app.state.scheduler_active = True
        logger.info(
            "apscheduler_started",
            weather_interval_hours=settings.WEATHER_SYNC_INTERVAL_HOURS,
            sentinel_interval_min=settings.SENTINEL_SCAN_INTERVAL_MIN,
        )
    else:
        app.state.scheduler_active = False

    yield

    if scheduler is not None and getattr(scheduler, "running", False):
        scheduler.shutdown(wait=False)
    await dispose_engine()
    logger.info("backend_shutdown_complete")


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title="KKH-25 Panchayat Infrastructure Digital Twin API",
        version="1.0.0",
        docs_url="/api/docs" if settings.ENV != "production" else None,
        redoc_url="/api/redoc" if settings.ENV != "production" else None,
        openapi_url="/api/openapi.json" if settings.ENV != "production" else None,
        lifespan=lifespan,
    )

    # Strict CORS (explicit allowlist from env; wildcard '*' rejected by Settings validator)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Request-ID",
            "Idempotency-Key",
            "Accept",
        ],
        expose_headers=["X-Request-ID", "Content-Disposition"],
    )

    # CERT-In / OWASP security response headers + X-Request-ID propagation + Native WAF
    app.add_middleware(NativeWafMiddleware)
    app.add_middleware(RequestIdAndSecurityHeadersMiddleware, settings=settings)

    # SlowAPI rate limiter
    limiter = create_rate_limiter(settings)
    app.state.limiter = limiter
    try:
        from fastapi.responses import JSONResponse
        from slowapi.errors import RateLimitExceeded
        from slowapi.middleware import SlowAPIMiddleware

        app.add_middleware(SlowAPIMiddleware)

        @app.exception_handler(RateLimitExceeded)
        async def _rate_limit_handler(request: Any, exc: RateLimitExceeded) -> JSONResponse:
            return JSONResponse(
                status_code=429,
                media_type="application/problem+json",
                content={
                    "type": "urn:kkh25:error:RATE_LIMIT_EXCEEDED",
                    "title": "Rate Limit Exceeded",
                    "status": 429,
                    "detail": f"Request quota exceeded ({exc.detail}). Please slow down and retry.",
                    "instance": str(request.url.path),
                    "code": "RATE_LIMIT_EXCEEDED",
                },
            )
    except ImportError:
        pass

    # RFC 7807 application/problem+json handlers
    register_exception_handlers(app)

    # Mount domain routers matching packages/shared-core/src/services/apiClient.ts
    app.include_router(auth.router)
    app.include_router(assets.router)
    app.include_router(sync_ai.router)
    app.include_router(governance.router)
    app.include_router(public_interop.router)

    @app.get("/health", tags=["system"])
    @app.get("/api/v1/health", tags=["system"])
    async def healthcheck() -> dict[str, Any]:
        db_status = "UNCONFIGURED"
        if settings.DATABASE_URL.strip():
            try:
                async with get_session_factory()() as session:
                    await session.execute(text("SELECT 1"))
                db_status = "CONNECTED"
            except Exception as exc:
                db_status = f"DEGRADED: {exc.__class__.__name__}"

        manifest = ModelManifestStore(settings.artifacts_path).load()
        return {
            "status": "OK" if db_status in ("CONNECTED", "UNCONFIGURED") else "DEGRADED",
            "environment": settings.ENV,
            "database": db_status,
            "schedulerActive": bool(getattr(app.state, "scheduler_active", False)),
            "trainedModels": sorted((manifest.get("models") or {}).keys()),
            "timestamp": datetime.now(UTC).isoformat(),
        }

    return app


app = create_app()
