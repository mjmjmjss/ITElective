"""Liveness and dependency-readiness endpoints for Reflex deployments."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from app.backend.services import firebase_service
from app.backend.services.firebase_service import FirebaseServiceError

logger = logging.getLogger(__name__)


async def live(_: Request) -> JSONResponse:
    """Report that the application process can serve requests."""
    return JSONResponse({"status": "ok", "checks": {"application": "ok"}})


async def ready(_: Request) -> JSONResponse:
    """Check Firebase configuration and Firestore API network reachability."""
    try:
        project_id = firebase_service._get_project_id()
        firebase_service._get_api_key()
    except FirebaseServiceError:
        logger.warning(
            "Readiness check failed because Firebase is not configured",
            extra={"event": "health_check_failed", "operation": "readiness"},
        )
        return JSONResponse(
            {
                "status": "not_ready",
                "checks": {
                    "application": "ok",
                    "firebase_firestore": "not_configured",
                },
            },
            status_code=503,
        )

    url = (
        f"{firebase_service.FIRESTORE_API_BASE}/projects/{project_id}"
        "/databases/(default)"
    )
    try:
        response = await firebase_service._get_http_client().get(
            url,
            timeout=3.0,
        )
    except httpx.HTTPError as exc:
        logger.warning(
            "Readiness check could not reach the Firestore API",
            extra={
                "event": "health_check_failed",
                "operation": "firestore_reachability",
                "error_type": type(exc).__name__,
            },
            exc_info=True,
        )
        return JSONResponse(
            {
                "status": "not_ready",
                "checks": {
                    "application": "ok",
                    "firebase_firestore": "unreachable",
                },
            },
            status_code=503,
        )

    reachable_statuses = {200, 201, 202, 204, 401, 403, 429}
    if response.status_code not in reachable_statuses:
        logger.warning(
            "Firestore API readiness probe returned an unavailable response",
            extra={
                "event": "health_check_failed",
                "operation": "firestore_reachability",
                "status_code": response.status_code,
            },
        )
        return JSONResponse(
            {
                "status": "not_ready",
                "checks": {
                    "application": "ok",
                    "firebase_firestore": "unavailable",
                },
            },
            status_code=503,
        )

    return JSONResponse(
        {
            "status": "ok",
            "checks": {
                "application": "ok",
                "firebase_firestore": "reachable",
                "firestore_authentication": "per-user; not tested by public probe",
            },
        }
    )


@asynccontextmanager
async def lifespan(_: Starlette) -> AsyncIterator[None]:
    logger.info(
        "Application started",
        extra={"event": "application_started", "operation": "startup"},
    )
    try:
        yield
    except Exception:
        logger.exception(
            "Application lifespan failed",
            extra={"event": "application_lifespan_failed"},
        )
        raise
    finally:
        await firebase_service.close_http_clients()
        logger.info(
            "Application stopped",
            extra={"event": "application_stopped", "operation": "shutdown"},
        )


health_api = Starlette(
    routes=[
        Route("/health/live", live, methods=["GET"]),
        Route("/health/ready", ready, methods=["GET"]),
    ],
    lifespan=lifespan,
)
