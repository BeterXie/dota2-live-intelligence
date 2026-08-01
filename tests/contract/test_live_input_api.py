from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.api import create_app
from app.api.dependencies import require_loopback
from app.domain.draft import (
    DraftCandidatePlayer,
    DraftContextTeam,
    DraftPreparation,
    DraftSlot,
    DraftVersion,
)
from app.domain.heroes import Hero
from app.domain.live_state import GameStateSnapshot
from app.services.drafts import DraftService
from app.services.game_states import GameStateService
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


class GameStateRepository:
    def __init__(self) -> None:
        self.snapshots: list[GameStateSnapshot] = []

    def append_manual(self, snapshot: GameStateSnapshot) -> GameStateSnapshot:
        saved = replace(snapshot, snapshot_id=len(self.snapshots) + 1)
        self.snapshots.append(saved)
        return saved

    def latest(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> GameStateSnapshot | None:
        eligible = [
            snapshot
            for snapshot in self.snapshots
            if snapshot.raybet_match_id == match_id
            and snapshot.map_number == map_number
            and snapshot.captured_at <= as_of
        ]
        return eligible[-1] if eligible else None


class DraftContextService:
    def prepare(
        self, match_id: str, *, as_of: datetime | None
    ) -> DraftPreparation:
        effective_as_of = as_of or datetime.now(UTC)
        return DraftPreparation(
            status="ready",
            reason="draft_context.ready",
            source="provider_identity_crosswalk",
            teams=(
                DraftContextTeam(
                    match_side="team_one",
                    canonical_team_id=1,
                    team_name="Radiant",
                    roster_match_id=100,
                    players=(
                        DraftCandidatePlayer(
                            player_id=101,
                            player_name="Radiant Carry",
                            position=1,
                            confidence=0.9,
                            position_source="historical_pattern",
                        ),
                    ),
                ),
                DraftContextTeam(
                    match_side="team_two",
                    canonical_team_id=2,
                    team_name="Dire",
                    roster_match_id=None,
                    players=(),
                ),
            ),
            heroes=(Hero(1, "Anti-Mage", "agi", "Melee", "Carry", "antimage"),),
            as_of=effective_as_of,
        )


def payload() -> dict[str, object]:
    return {
        "actor": "operator",
        "slots": [
            {
                "canonical_team_id": 1 if side == "radiant" else 2,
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


def test_draft_context_exposes_mapped_teams_roster_and_hero_catalog() -> None:
    app = create_app(  # type: ignore[arg-type]
        StubMatchService(),
        draft_context_service=DraftContextService(),
    )

    response = TestClient(app).get(
        "/api/matches/match-1/maps/1/draft/context",
        params={"as_of": "2026-08-01T12:00:00Z"},
    )

    assert response.status_code == 200
    assert response.json()["source"] == "provider_identity_crosswalk"
    assert response.json()["teams"][0]["canonical_team_id"] == 1
    assert response.json()["teams"][0]["players"][0] == {
        "player_id": 101,
        "player_name": "Radiant Carry",
        "position": 1,
        "confidence": 0.9,
        "position_source": "historical_pattern",
    }
    assert response.json()["heroes"][0]["image_url"].endswith(
        "/antimage.png"
    )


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


def test_loopback_game_state_correction_is_normalized_and_replayable() -> None:
    repository = GameStateRepository()
    app = create_app(
        StubMatchService(),
        game_state_service=GameStateService(repository),
    )  # type: ignore[arg-type]
    app.dependency_overrides[require_loopback] = lambda: None
    client = TestClient(app)

    corrected = client.post(
        "/api/matches/match-1/maps/1/game-state/corrections",
        json={
            "actor": "operator",
            "game_time_seconds": 600,
            "radiant_networth": 20_000,
            "dire_networth": 18_500,
            "radiant_kills": 10,
            "dire_kills": 7,
        },
    )
    replayed = client.get(
        "/api/matches/match-1/maps/1/game-state",
        params={"as_of": datetime.now(UTC).isoformat()},
    )

    assert corrected.status_code == 200
    assert replayed.status_code == 200
    assert replayed.json() == corrected.json()
    assert corrected.json()["source"] == "manual_correction"
    assert corrected.json()["confidence"] == 1.0
    assert corrected.json()["networth_lead"] == 1_500
    assert "screenshot" not in corrected.text


def test_remote_game_state_write_is_rejected() -> None:
    app = create_app(
        StubMatchService(),
        game_state_service=GameStateService(GameStateRepository()),
    )  # type: ignore[arg-type]

    response = TestClient(app).post(
        "/api/matches/match-1/maps/1/game-state/corrections",
        json={
            "actor": "operator",
            "game_time_seconds": 600,
            "radiant_networth": 20_000,
            "dire_networth": 18_500,
        },
    )

    assert response.status_code == 403
