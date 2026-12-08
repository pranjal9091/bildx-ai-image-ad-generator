"""FastAPI application factory, lifespan management, and global error handling."""

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.ai.registry import get_ai_provider as resolve_ai_provider
from app.ai.registry import get_image_provider as resolve_image_provider
from app.ai.services.creative_service import CreativeService
from app.ai.validation.grounding import GroundingValidator
from app.api.v1.endpoints.health import router as health_router
from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.exceptions import BILDXException
from app.core.logging import setup_logging
from app.db.database import init_db
from app.db.repository import SQLiteJobRepository
from app.models.domain import utc_now
from app.services.image_compositor import ImageCompositor
from app.services.image_downloader import ImageDownloader
from app.workers.governor import ConcurrencyGovernor
from app.workers.manager import WorkerManager

logger = logging.getLogger("bildx.main")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan context manager for startup and graceful shutdown."""
    settings = getattr(app.state, "settings", None) or get_settings()
    setup_logging(settings.log_level)
    logger.info(f"Starting {settings.app_name} [{settings.app_env}]...")

    # Ensure required persistence and storage directories exist
    settings.ensure_directories()

    # Initialize SQLite schema and verify WAL journal mode
    await init_db(settings.db_path)
    logger.info("Database and persistence initialized successfully.")

    # Initialize shared repository on app.state
    repository = getattr(app.state, "repository", None)
    if repository is None:
        repository = SQLiteJobRepository(db_path=settings.db_path)
        app.state.repository = repository

    # Initialize shared worker manager on app.state if not pre-injected
    worker_manager = getattr(app.state, "worker_manager", None)
    if worker_manager is None:
        provider = resolve_ai_provider(settings=settings)
        image_provider = resolve_image_provider(settings=settings)
        creative_service = CreativeService(
            provider=provider,
            validator=GroundingValidator(),
            max_retries=settings.max_retries,
            image_provider=image_provider,
        )
        downloader = ImageDownloader(settings=settings)
        compositor = ImageCompositor()
        governor = ConcurrencyGovernor(
            max_concurrent_provider_calls=settings.max_concurrent_provider_calls,
        )
        worker_manager = WorkerManager(
            repository=repository,
            creative_service=creative_service,
            image_downloader=downloader,
            image_compositor=compositor,
            governor=governor,
            settings=settings,
            metrics=governor.metrics,
        )
        app.state.worker_manager = worker_manager

    # Start worker manager (reclaims orphaned leases and spawns workers)
    if not worker_manager.is_running:
        await worker_manager.start()

    yield

    logger.info("Shutting down application cleanly...")
    if worker_manager and worker_manager.is_running:
        await worker_manager.stop(timeout=5.0)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    app_settings = settings or get_settings()

    app = FastAPI(
        title=app_settings.app_name,
        description=(
            "BILDX AI Image-Ad Generator — High-reliability asynchronous ad generation engine."
        ),
        version="0.1.0",
        docs_url="/docs" if (app_settings.debug or app_settings.app_env != "production") else None,
        redoc_url=(
            "/redoc" if (app_settings.debug or app_settings.app_env != "production") else None
        ),
        lifespan=lifespan,
    )
    app.state.settings = app_settings

    # CORS configuration - strict trusted origin whitelist, non-wildcard credentialed
    app.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    # Global Domain Exception Handler
    @app.exception_handler(BILDXException)
    async def bildx_exception_handler(request: Request, exc: BILDXException) -> JSONResponse:
        logger.warning(
            f"Handled domain exception on {request.method} {request.url.path}: {exc.message} "
            f"[{exc.error_code}]"
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "detail": exc.message,
                "error_code": exc.error_code,
                "status_code": exc.status_code,
                "timestamp": utc_now().isoformat(),
                "details": exc.details,
            },
        )

    # Validation Error Handler
    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        logger.warning(f"Request validation error on {request.method} {request.url.path}: {exc}")
        # Clean error details to prevent excessive system leakage
        sanitized_errors = [
            {"loc": err["loc"], "msg": err["msg"], "type": err["type"]} for err in exc.errors()
        ]
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={
                "detail": "Invalid request parameters or payload.",
                "error_code": "VALIDATION_ERROR",
                "status_code": status.HTTP_422_UNPROCESSABLE_ENTITY,
                "timestamp": utc_now().isoformat(),
                "details": {"errors": sanitized_errors},
            },
        )

    # Catch-all Exception Handler: Never expose internal tracebacks or system paths
    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(f"Unhandled server error on {request.method} {request.url.path}: {exc}")
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "detail": "An internal server error occurred. Please try again later.",
                "error_code": "INTERNAL_SERVER_ERROR",
                "status_code": status.HTTP_500_INTERNAL_SERVER_ERROR,
                "timestamp": utc_now().isoformat(),
                "details": {},
            },
        )

    # Root healthz endpoint (for container orchestrators / load balancers)
    app.include_router(health_router, prefix="")

    # API v1 endpoints
    app.include_router(api_v1_router, prefix=app_settings.api_v1_prefix)

    return app


# Default ASGI application instance
app = create_app()
