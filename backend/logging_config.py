"""Structured JSON logging (structlog) + RFC 7807 Problem Details helpers."""

from __future__ import annotations

import logging
import sys
from contextvars import ContextVar
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="")


def _inject_request_id(
    _logger: Any, _method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    req_id = request_id_ctx.get()
    if req_id:
        event_dict["request_id"] = req_id
    return event_dict


def configure_logging(log_level: str = "INFO") -> None:
    """Configure structlog to emit clean JSON logs with X-Request-ID correlation."""
    level = getattr(logging, log_level.upper(), logging.INFO)
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=level, force=True)

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            _inject_request_id,
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> structlog.BoundLogger:
    return structlog.get_logger(name)


class ProblemException(Exception):
    """RFC 7807 application/problem+json domain exception."""

    def __init__(
        self,
        *,
        status: int,
        title: str,
        detail: str,
        code: str | None = None,
        problem_type: str = "about:blank",
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status = status
        self.title = title
        self.detail = detail
        self.code = code
        self.problem_type = problem_type
        self.headers = headers or {}


def problem_response(
    *,
    status: int,
    title: str,
    detail: str,
    instance: str = "",
    code: str | None = None,
    problem_type: str = "about:blank",
    request_id: str | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    rid = request_id or request_id_ctx.get() or ""
    body: dict[str, Any] = {
        "type": problem_type,
        "title": title,
        "status": status,
        "detail": detail,
        "instance": instance,
        "requestId": rid,
    }
    if code:
        body["code"] = code

    response_headers = dict(headers or {})
    if rid:
        response_headers["X-Request-ID"] = rid

    return JSONResponse(
        status_code=status,
        content=body,
        media_type="application/problem+json",
        headers=response_headers,
    )


def register_exception_handlers(app: FastAPI) -> None:
    logger = get_logger("kkh25.errors")

    @app.exception_handler(ProblemException)
    async def _handle_problem(request: Request, exc: ProblemException) -> JSONResponse:
        return problem_response(
            status=exc.status,
            title=exc.title,
            detail=exc.detail,
            instance=str(request.url.path),
            code=exc.code,
            problem_type=exc.problem_type,
            headers=exc.headers,
        )

    @app.exception_handler(Exception)
    async def _handle_unhandled(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_server_error", path=str(request.url.path), error=str(exc))
        return problem_response(
            status=500,
            title="Internal Server Error",
            detail="An unexpected server error occurred. Reference X-Request-ID for audit lookup.",
            instance=str(request.url.path),
            code="INTERNAL_ERROR",
        )
