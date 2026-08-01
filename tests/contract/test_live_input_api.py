from __future__ import annotations

from datetime import datetime

from fastapi.testclient import TestClient

from app.api import create_app
from app.api.dependencies import require_loopback
from app.domain.draft import DraftSlot, DraftVersion
from app.services.drafts import DraftService
from tests.contract.test_matches_api import StubMatchService


class Repository:
    def __init__(self) -> None:
        self.versions: list[DraftVersion] = []

    def save(
        self,
        *,
        match_id: str,
        map_number: int,
        slots: tuple[DraftSlot, ...],
        is_locked: bool,
        actor: str,
        created_at: datetime,
    ) -> DraftVersion:
        version = DraftVersion(
            match_id,
            map_number,
            len(self.versions) + 1,
            slots,
            "manual" if not self.versions else "manual_correction",
            is_locked,
            actor,
            created_at,
        )
        self.versions.append(version)
        return version

    def latest(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> DraftVersion | None:
        return self.versions[-1] if self.versions else None


def payload() -> dict[str, object]:
    return {
        "actor": "operator",
        "slots": [
            {
                "team_id": 1 if side == "radiant" else 2,
                "side": side,
                "position": position,
                "hero_id": hero_id,
                "player_id": None,
            }
            for hero_id, (side, position) in enumerate(
                (
                    *(("radiant", position) for position in range(1, 6)),
                    *(("dire", position) for position in range(1, 6)),
                ),
                start=1,
            )
        ],
    }


def test_loopback_can_save_and_lock_without_mutating_prior_version() -> None:
    repository = Repository()
    app = create_app(  # type: ignore[arg-type]
        StubMatchService(), DraftService(repository)
    )
    app.dependency_overrides[require_loopback] = lambda: None
    client = TestClient(app)

    saved = client.post("/api/matches/match-1/maps/1/draft", json=payload())
    locked = client.post(
        "/api/matches/match-1/maps/1/draft/lock", json={"actor": "operator"}
    )

    assert saved.status_code == 200 and saved.json()["version"] == 1
    assert not saved.json()["is_locked"]
    assert locked.status_code == 200 and locked.json()["version"] == 2
    assert locked.json()["is_locked"]
    assert not repository.versions[0].is_locked


def test_remote_write_is_rejected_and_duplicate_hero_is_stable_422() -> None:
    app = create_app(  # type: ignore[arg-type]
        StubMatchService(), DraftService(Repository())
    )
    assert TestClient(app).post(
        "/api/matches/match-1/maps/1/draft", json=payload()
    ).status_code == 403

    app.dependency_overrides[require_loopback] = lambda: None
    invalid = payload()
    request_slots = invalid["slots"]
    assert isinstance(request_slots, list) and isinstance(request_slots[-1], dict)
    request_slots[-1]["hero_id"] = 1
    response = TestClient(app).post(
        "/api/matches/match-1/maps/1/draft", json=invalid
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "draft.hero_duplicate"
