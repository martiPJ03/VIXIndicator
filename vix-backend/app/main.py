"""FastAPI application factory.

Run with: uvicorn app.main:create_app --factory

This process only serves requests; collecting data is the worker's job.
"""

import logging

from fastapi import FastAPI

from app.api.errors import register_exception_handlers
from app.api.vix_routes import router
from app.config import get_settings


def create_app() -> FastAPI:
    logging.basicConfig(
        level=get_settings().log_level.upper(),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )

    app = FastAPI(title="VIX API", version="1")
    register_exception_handlers(app)
    app.include_router(router)
    return app
