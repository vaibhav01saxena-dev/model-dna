"""FastAPI application factory and entrypoint for Model DNA."""

import logging
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.compiler_routes import router as compiler_router
from app.api.evaluation_routes import router as evaluation_router
from app.api.execution_routes import router as execution_router
from app.api.fingerprint_routes import router as fingerprint_router
from app.api.mutation_routes import router as mutation_router
from app.api.provider_routes import router as provider_router
from app.api.qualification_routes import router as qualification_router
from app.api.routes import router as api_router
from app.api.test_generation_routes import router as test_gen_router
from app.config import Settings, get_settings
from app.exceptions import register_exception_handlers
from app.execution.runner import ExecutionManager
from app.logging_config import configure_logging
from app.storage.database import initialize_database
from app.storage.execution_db import recover_interrupted_runs

logger = logging.getLogger(__name__)


def create_app(settings_override: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = settings_override or get_settings()
    configure_logging(settings.log_level)

    execution_manager = ExecutionManager()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
        logger.info(
            "Starting %s v%s (env=%s, mode=%s)",
            settings.app_name,
            settings.app_version,
            settings.app_env,
            settings.operating_mode,
        )
        initialize_database(settings.resolved_database_path)
        recovered = recover_interrupted_runs(settings.resolved_database_path)
        if recovered:
            logger.warning(
                "Recovered %d interrupted execution run(s) across startup.",
                recovered,
            )
        yield
        await execution_manager.shutdown_all()
        logger.info("Shutting down %s", settings.app_name)

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Model DNA backend API (Phase 9 — Model Qualification & Decision Engine).",
        lifespan=lifespan,
    )
    application.state.execution_manager = execution_manager

    if settings_override is not None:
        application.dependency_overrides[get_settings] = lambda: settings_override

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-Request-ID"],
    )

    @application.middleware("http")
    async def request_context_middleware(request: Request, call_next) -> Response:
        request_id = request.headers.get("X-Request-ID") or uuid4().hex[:12]
        request.state.request_id = request_id
        start = time.perf_counter()
        response = await call_next(request)
        duration_ms = (time.perf_counter() - start) * 1000.0
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "%s %s -> %d (%.2fms, req_id=%s)",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
            request_id,
        )
        return response

    register_exception_handlers(application)
    application.include_router(api_router)
    application.include_router(compiler_router)
    application.include_router(test_gen_router)
    application.include_router(mutation_router)
    application.include_router(provider_router)
    application.include_router(execution_router)
    application.include_router(evaluation_router)
    application.include_router(fingerprint_router)
    application.include_router(qualification_router)
    return application


app = create_app()
