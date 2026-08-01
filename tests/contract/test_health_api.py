from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.api import create_app
from app.domain.health import ComponentHealth
from app.services.health import HealthService
from tests.contract.test_matches_api import StubMatchService

NOW = datetime(2026, 8, 1, 18, tzinfo=UTC)


class Store:
    def list(self) -> tuple[ComponentHealth, ...]:
        return (
            ComponentHealth(
                "strategy",
                "ok",
                NOW,
                NOW,
                None,
                None,
                (("evaluated", 3),),
            ),
        )


def test_health_api_is_read_only_and_exposes_safe_component_status() -> None:
    app = create_app(
        StubMatchService(),  # type: ignore[arg-type]
        health_service=HealthService(Store()),
    )
    client = TestClient(app)

    assert client.get("/api/health").status_code == 200
    response = client.get("/api/health/components")

    assert response.status_code == 200
    assert response.json()[0]["component"] == "strategy"
    assert response.json()[0]["details"] == {"evaluated": 3}
    assert client.post("/api/health/components").status_code == 405
