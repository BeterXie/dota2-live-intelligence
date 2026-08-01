from __future__ import annotations

from dataclasses import replace

from fastapi.testclient import TestClient

from app.api import create_app
from app.api.dependencies import require_loopback
from app.domain.teams import ProviderTeamIdentity
from app.services.team_identities import TeamIdentityService
from tests.contract.test_matches_api import StubMatchService


class Repository:
    def __init__(self) -> None:
        self.values: list[ProviderTeamIdentity] = []

    def record(
        self, identity: ProviderTeamIdentity, *, created_by: str
    ) -> ProviderTeamIdentity:
        assert created_by == "operator"
        saved = replace(identity, mapping_id=len(self.values) + 1)
        self.values.append(saved)
        return saved


def test_loopback_records_explicit_provider_ids_without_generic_team_id() -> None:
    repository = Repository()
    app = create_app(
        StubMatchService(),
        team_identity_service=TeamIdentityService(repository),
    )  # type: ignore[arg-type]
    app.dependency_overrides[require_loopback] = lambda: None

    response = TestClient(app).post(
        "/api/team-identities",
        json={
            "canonical_team_id": 101,
            "raybet_team_id": 201,
            "opendota_team_id": 301,
            "stratz_team_id": 401,
            "actor": "operator",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "mapping_id": 1,
        "canonical_team_id": 101,
        "raybet_team_id": 201,
        "opendota_team_id": 301,
        "stratz_team_id": 401,
        "source": "manual",
        "observed_at": response.json()["observed_at"],
    }
    assert "team_id" not in response.json()


def test_mapping_requires_loopback_and_at_least_one_provider_id() -> None:
    app = create_app(
        StubMatchService(),
        team_identity_service=TeamIdentityService(Repository()),
    )  # type: ignore[arg-type]
    payload = {"canonical_team_id": 101, "actor": "operator"}

    assert TestClient(app).post("/api/team-identities", json=payload).status_code == 403
    app.dependency_overrides[require_loopback] = lambda: None
    invalid = TestClient(app).post("/api/team-identities", json=payload)

    assert invalid.status_code == 422
    assert invalid.json()["detail"]["code"] == (
        "team_identity.provider_id_required"
    )
