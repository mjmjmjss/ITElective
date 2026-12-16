from __future__ import annotations

import json
import logging
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from app.backend.health import health_api
from app.backend.services.firebase_service import FirebaseServiceError
from app.backend.utils.logging_config import JsonLogFormatter
from app.backend.utils.sync_observability import retry_delay_seconds


class HealthEndpointTests(unittest.IsolatedAsyncioTestCase):
    async def request(self, path: str) -> httpx.Response:
        transport = httpx.ASGITransport(app=health_api)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            return await client.get(path)

    async def test_liveness_reports_application_up(self) -> None:
        response = await self.request("/health/live")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["checks"]["application"], "ok")

    async def test_readiness_reports_firestore_reachable_without_auth_probe(self) -> None:
        fake_client = SimpleNamespace(
            get=AsyncMock(return_value=SimpleNamespace(status_code=403))
        )
        with (
            patch(
                "app.backend.health.firebase_service._get_project_id",
                return_value="example-project",
            ),
            patch(
                "app.backend.health.firebase_service._get_api_key",
                return_value="not-logged",
            ),
            patch(
                "app.backend.health.firebase_service._get_http_client",
                return_value=fake_client,
            ),
        ):
            response = await self.request("/health/ready")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["checks"]["firebase_firestore"], "reachable")
        self.assertNotIn("not-logged", response.text)

    async def test_readiness_returns_service_unavailable_when_not_configured(self) -> None:
        with patch(
            "app.backend.health.firebase_service._get_project_id",
            side_effect=FirebaseServiceError("missing"),
        ):
            response = await self.request("/health/ready")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json()["checks"]["firebase_firestore"],
            "not_configured",
        )

    async def test_readiness_returns_service_unavailable_on_network_error(self) -> None:
        fake_client = SimpleNamespace(
            get=AsyncMock(
                side_effect=httpx.ConnectError("connection failed")
            )
        )
        with (
            patch(
                "app.backend.health.firebase_service._get_project_id",
                return_value="example-project",
            ),
            patch(
                "app.backend.health.firebase_service._get_api_key",
                return_value="not-logged",
            ),
            patch(
                "app.backend.health.firebase_service._get_http_client",
                return_value=fake_client,
            ),
        ):
            response = await self.request("/health/ready")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["checks"]["firebase_firestore"], "unreachable")

    async def test_readiness_rejects_missing_firestore_database(self) -> None:
        fake_client = SimpleNamespace(
            get=AsyncMock(return_value=SimpleNamespace(status_code=404))
        )
        with (
            patch(
                "app.backend.health.firebase_service._get_project_id",
                return_value="example-project",
            ),
            patch(
                "app.backend.health.firebase_service._get_api_key",
                return_value="not-logged",
            ),
            patch(
                "app.backend.health.firebase_service._get_http_client",
                return_value=fake_client,
            ),
        ):
            response = await self.request("/health/ready")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["checks"]["firebase_firestore"], "unavailable")


class LoggingAndRetryTests(unittest.TestCase):
    def test_json_logging_redacts_credentials(self) -> None:
        record = logging.LogRecord(
            name="app.backend.test",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg="request failed ?key=secret-key Bearer access-token",
            args=(),
            exc_info=None,
        )

        output = JsonLogFormatter().format(record)
        payload = json.loads(output)

        self.assertEqual(payload["level"], "ERROR")
        self.assertNotIn("secret-key", output)
        self.assertNotIn("access-token", output)

    def test_exception_traceback_is_kept_and_redacted(self) -> None:
        try:
            raise RuntimeError("request failed ?key=private-value")
        except RuntimeError:
            exc_info = sys.exc_info()
        record = logging.LogRecord(
            name="app.backend.test",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg="Firebase request failed",
            args=(),
            exc_info=exc_info,
        )

        payload = json.loads(JsonLogFormatter().format(record))

        self.assertIn("RuntimeError", payload["exception"])
        self.assertNotIn("private-value", payload["exception"])

    def test_retry_backoff_is_bounded(self) -> None:
        delays = [retry_delay_seconds(attempt) for attempt in range(1, 9)]

        self.assertEqual(delays, [2.5, 5.0, 10.0, 20.0, 40.0, 60.0, 60.0, 60.0])


if __name__ == "__main__":
    unittest.main()
