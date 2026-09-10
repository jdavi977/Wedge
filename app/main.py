import logging
import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api import errors, health, runs
from app.config import settings
from app.config.secrets import SPENDING_KEY_NAMES, keyChecker

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

logging.basicConfig(
    level=LOG_LEVEL,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

logger = logging.getLogger("api")

DEFAULT_ALLOWED_ORIGINS = "http://localhost:5173"


def _allowed_origins() -> list[str]:
    raw = os.getenv("ALLOWED_ORIGINS", "")
    origins = [origin.strip() for origin in raw.split(",") if origin.strip()]
    return origins or [DEFAULT_ALLOWED_ORIGINS]


def _require_spending_keys() -> None:
    """Fail at boot when a pipeline-running instance has no API keys.
    """
    if settings.DEMO_READ_ONLY:
        return
    for name in SPENDING_KEY_NAMES:
        keyChecker(name)


def create_app() -> FastAPI:
    _require_spending_keys()

    app = FastAPI()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=_allowed_origins(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Retry-After", "X-RateLimit-Reason"],
    )

    @app.middleware("http")
    async def add_x_robots_tag(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/runs"):
            response.headers["X-Robots-Tag"] = "noindex, nofollow"
        return response

    app.include_router(health.router)
    app.include_router(runs.router)

    errors.register_exception_handlers(app)

    return app


app = create_app()
