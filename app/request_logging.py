"""Request correlation, access logging, and the last-resort error response."""

from __future__ import annotations

import logging
import re
import time
import uuid
from typing import Any

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from starlette.requests import Request

from app.logging_config import request_id_context

logger = logging.getLogger("expense_tracker")

_SAFE_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,128}")


def _request_id(request: Request) -> str:
    supplied = request.headers.get("X-Request-ID", "")
    return supplied if _SAFE_REQUEST_ID.fullmatch(supplied) else str(uuid.uuid4())


def install_request_logging(application: FastAPI) -> None:
    @application.middleware("http")
    async def log_request(request: Request, call_next: Any) -> Any:
        request_id = _request_id(request)
        token = request_id_context.set(request_id)
        started_at = time.perf_counter()
        context = {"method": request.method, "path": request.url.path}
        try:
            logger.info("request.started", extra=context)
            try:
                response = await call_next(request)
            except Exception:
                # Answered here, so the server does not print the raw traceback.
                logger.exception(
                    "request.failed", extra={**context, "status_code": 500}
                )
                response = JSONResponse(
                    {"detail": "Unexpected server error."}, status_code=500
                )
            else:
                logger.info(
                    "request.completed",
                    extra={
                        **context,
                        "status_code": response.status_code,
                        "duration_ms": round(
                            (time.perf_counter() - started_at) * 1000, 2
                        ),
                    },
                )
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            request_id_context.reset(token)
