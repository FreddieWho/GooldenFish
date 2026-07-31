"""XACP FastAPI Application Entry Point."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.agent_endpoints import AGENT_ROUTERS
from app.api.endpoints import ROUTERS
from app.api.reliability_endpoints import RELIABILITY_ROUTERS
from app.config import settings
from app.core.logging import configure_logging, get_logger
from app.core.result import ApiError

logger = get_logger("xacp.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan: startup and shutdown hooks."""
    configure_logging()
    logger.info(
        "application_startup",
        app_name=settings.app_name,
        version=settings.app_version,
        env=settings.app_env,
    )
    yield
    logger.info("application_shutdown")


def create_app() -> FastAPI:
    """Factory to create and configure the FastAPI application."""
    app = FastAPI(
        title=f"{settings.app_name} API",
        description="Xianyu Automation Control Plane - Backend API",
        version=settings.app_version,
        lifespan=lifespan,
        docs_url="/docs" if settings.debug else None,
        redoc_url="/redoc" if settings.debug else None,
    )

    # CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health")
    async def health_check():
        """Basic health check endpoint."""
        return {
            "status": "ok",
            "service": "xacp-api",
            "version": settings.app_version,
            "timestamp": __import__("datetime").datetime.now().isoformat(),
        }

    @app.get(f"{settings.api_v1_prefix}/health")
    async def api_health():
        """API v1 health check."""
        return {"status": "ok", "api_version": "v1"}

    @app.exception_handler(ApiError)
    async def api_error_handler(request: Request, exc: ApiError):
        """Map domain ApiError to the unified ApiResult envelope."""
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "success": False,
                "error": {"code": exc.code, "message": exc.message, "details": exc.details},
            },
        )

    @app.exception_handler(Exception)
    async def global_exception_handler(request, exc):
        logger.error("unhandled_exception", path=request.url.path, error=str(exc))
        return JSONResponse(
            status_code=500,
            content={"success": False, "error": {"code": "SERVER_ERROR", "message": "Internal server error"}},
        )

    # Mount each versioned sub-router directly (flat, avoids nested wrapping)
    for router in [*ROUTERS, *AGENT_ROUTERS, *RELIABILITY_ROUTERS]:
        app.include_router(router, prefix=settings.api_v1_prefix)

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.debug,
        workers=1 if settings.debug else 4,
    )
