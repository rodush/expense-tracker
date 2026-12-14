"""Translate domain and infrastructure failures into API responses."""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.requests import Request

from app.services.errors import LEDGER_UNAVAILABLE_MESSAGE, ServiceError

logger = logging.getLogger("expense_tracker")


async def _handle_service_error(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ServiceError)
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


async def _handle_database_error(request: Request, exc: Exception) -> JSONResponse:
    # No traceback: database errors can quote transaction descriptions.
    logger.error(
        "ledger.unavailable",
        extra={"path": request.url.path, "error_type": type(exc).__name__},
    )
    return JSONResponse(status_code=503, content={"detail": LEDGER_UNAVAILABLE_MESSAGE})


def install_error_handlers(application: FastAPI) -> None:
    application.add_exception_handler(ServiceError, _handle_service_error)
    application.add_exception_handler(SQLAlchemyError, _handle_database_error)
