"""Backfill explicit RayBet identities for the operator draft context.

Revision ID: 0011_draft_context_backfill
Revises: 0010_prematch_odds_v2
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any, TypedDict

import sqlalchemy as sa
from alembic import op

revision: str = "0011_draft_context_backfill"
down_revision: str | None = "0010_prematch_odds_v2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


class _ParsedTeam(TypedDict):
    provider_id: int
    names: set[str]


def upgrade() -> None:
    connection = op.get_bind()
    inspector = sa.inspect(connection)
    tables = set(inspector.get_table_names())
    raybet_rows = tuple(
        dict(row)
        for row in connection.execute(
            sa.text(
                """
                SELECT raybet_match_id, team_one, team_two, raw_json
                FROM raybet_matches
                """
            )
        ).mappings()
    )
    parsed = {
        str(row["raybet_match_id"]): teams
        for row in raybet_rows
        if (teams := _raybet_teams(row)) is not None
    }
    _append_match_state_corrections(connection, parsed)

    catalog = tuple(
        dict(row)
        for row in connection.execute(
            sa.text("SELECT team_id, name, tag FROM teams")
        ).mappings()
    )
    canonical_ids = {int(row["team_id"]) for row in catalog}
    mappings = _strict_mappings(connection, tables, parsed)
    exact = _exact_name_mappings(raybet_rows, parsed, catalog)
    for provider_id, canonical_id in exact.items():
        mappings.setdefault(
            provider_id, (canonical_id, "legacy_exact_name_backfill")
        )

    observed_at = datetime.now(UTC)
    for provider_id, (canonical_id, source) in sorted(mappings.items()):
        if canonical_id not in canonical_ids:
            continue
        payload = {
            "canonical_team_id": canonical_id,
            "raybet_team_id": provider_id,
            "opendota_team_id": None,
            "stratz_team_id": None,
            "source": source,
            "created_by": "migration:0011",
            "observed_at": observed_at.isoformat(),
        }
        input_hash = hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        connection.execute(
            sa.text(
                """
                INSERT INTO team_identity_mappings_v2 (
                    canonical_team_id, raybet_team_id, opendota_team_id,
                    stratz_team_id, source, created_by, input_hash,
                    observed_at
                ) VALUES (
                    :canonical_team_id, :raybet_team_id, NULL, NULL,
                    :source, :created_by, :input_hash, :observed_at
                )
                ON CONFLICT (input_hash) DO NOTHING
                """
            ),
            {**payload, "input_hash": input_hash},
        )


def downgrade() -> None:
    # Backfilled observations are append-only historical facts. Downgrading the
    # code revision deliberately leaves them intact instead of deleting history.
    pass


def _raybet_teams(
    row: Mapping[str, Any],
) -> tuple[_ParsedTeam, _ParsedTeam] | None:
    try:
        payload = json.loads(str(row["raw_json"]))
    except (TypeError, ValueError, json.JSONDecodeError):
        return None
    raw_teams = payload.get("team") if isinstance(payload, dict) else None
    if not isinstance(raw_teams, list):
        return None
    ordered = sorted(
        (team for team in raw_teams if isinstance(team, dict)),
        key=lambda team: _positive_int(team.get("pos")) or 99,
    )
    if len(ordered) != 2:
        return None
    result: list[_ParsedTeam] = []
    fallback_names = (row["team_one"], row["team_two"])
    for index, team in enumerate(ordered):
        provider_id = _positive_int(team.get("team_id")) or _positive_int(
            team.get("id")
        )
        if provider_id is None:
            return None
        names = {
            str(value).strip().casefold()
            for value in (
                team.get("team_name"),
                team.get("team_short_name"),
                fallback_names[index],
            )
            if value is not None and str(value).strip()
        }
        result.append({"provider_id": provider_id, "names": names})
    if result[0]["provider_id"] == result[1]["provider_id"]:
        return None
    return result[0], result[1]


def _append_match_state_corrections(
    connection: Any,
    parsed: Mapping[str, tuple[_ParsedTeam, _ParsedTeam]],
) -> None:
    latest_rows = tuple(
        connection.execute(
            sa.text(
                """
                SELECT DISTINCT ON (raybet_match_id)
                    snapshot_id, raybet_match_id, phase, raybet_match_type,
                    tournament, team_one_name, team_two_name,
                    raybet_team_one_id, raybet_team_two_id, scheduled_at,
                    best_of, status, current_map, observed_at
                FROM match_state_snapshots_v2
                ORDER BY raybet_match_id, observed_at DESC, snapshot_id DESC
                """
            )
        ).mappings()
    )
    for row in latest_rows:
        if (
            row["raybet_team_one_id"] is not None
            or row["raybet_team_two_id"] is not None
        ):
            continue
        teams = parsed.get(str(row["raybet_match_id"]))
        if teams is None:
            continue
        first_id = teams[0]["provider_id"]
        second_id = teams[1]["provider_id"]
        state = {
            "phase": str(row["phase"]),
            "raybet_match_type": int(row["raybet_match_type"]),
            "tournament": row["tournament"],
            "team_one_name": str(row["team_one_name"]),
            "team_two_name": str(row["team_two_name"]),
            "raybet_team_one_id": first_id,
            "raybet_team_two_id": second_id,
            "scheduled_at": row["scheduled_at"],
            "best_of": row["best_of"],
            "status": str(row["status"]),
            "current_map": row["current_map"],
        }
        state_hash = hashlib.sha256(
            json.dumps(state, default=str, sort_keys=True).encode()
        ).hexdigest()
        connection.execute(
            sa.text(
                """
                INSERT INTO match_state_snapshots_v2 (
                    raybet_match_id, phase, raybet_match_type, tournament,
                    team_one_name, team_two_name, raybet_team_one_id,
                    raybet_team_two_id, scheduled_at, best_of, status,
                    current_map, state_hash, observed_at
                ) VALUES (
                    :raybet_match_id, :phase, :raybet_match_type,
                    :tournament, :team_one_name, :team_two_name,
                    :raybet_team_one_id, :raybet_team_two_id, :scheduled_at,
                    :best_of, :status, :current_map, :state_hash, :observed_at
                )
                ON CONFLICT (raybet_match_id, observed_at) DO NOTHING
                """
            ),
            {
                "raybet_match_id": str(row["raybet_match_id"]),
                **state,
                "state_hash": state_hash,
                "observed_at": row["observed_at"] + timedelta(microseconds=1),
            },
        )


def _strict_mappings(
    connection: Any,
    tables: set[str],
    parsed: Mapping[str, tuple[_ParsedTeam, _ParsedTeam]],
) -> dict[int, tuple[int, str]]:
    if "strict_live_map_mappings" not in tables:
        return {}
    invalidation_join = ""
    invalidation_filter = ""
    if "strict_live_map_mapping_invalidations" in tables:
        invalidation_join = """
            LEFT JOIN strict_live_map_mapping_invalidations AS invalidation
              ON invalidation.mapping_id = mapping.mapping_id
        """
        invalidation_filter = "WHERE invalidation.mapping_id IS NULL"
    rows = connection.execute(
        sa.text(
            f"""
            SELECT mapping.raybet_match_id, mapping.team_one_id,
                   mapping.team_two_id, mapping.canonical_team_one_id,
                   mapping.canonical_team_two_id
            FROM strict_live_map_mappings AS mapping
            {invalidation_join}
            {invalidation_filter}
            """
        )
    ).mappings()
    candidates: dict[int, set[int]] = defaultdict(set)
    for row in rows:
        teams = parsed.get(str(row["raybet_match_id"]))
        if teams is None:
            continue
        pairs = (
            (row["team_one_id"], row["canonical_team_one_id"], teams[0]),
            (row["team_two_id"], row["canonical_team_two_id"], teams[1]),
        )
        for provider, canonical, parsed_team in pairs:
            if _positive_int(provider) != parsed_team["provider_id"]:
                continue
            canonical_id = _positive_int(canonical)
            if canonical_id is not None:
                candidates[parsed_team["provider_id"]].add(canonical_id)
    return {
        provider_id: (next(iter(canonical_ids)), "legacy_strict_mapping_backfill")
        for provider_id, canonical_ids in candidates.items()
        if len(canonical_ids) == 1
    }


def _exact_name_mappings(
    raybet_rows: tuple[Mapping[str, Any], ...],
    parsed: Mapping[str, tuple[_ParsedTeam, _ParsedTeam]],
    catalog: tuple[Mapping[str, Any], ...],
) -> dict[int, int]:
    canonical_by_name: dict[str, set[int]] = defaultdict(set)
    for row in catalog:
        for value in (row["name"], row["tag"]):
            if value is not None and str(value).strip():
                canonical_by_name[str(value).strip().casefold()].add(
                    int(row["team_id"])
                )
    candidates: dict[int, set[int]] = defaultdict(set)
    for row in raybet_rows:
        teams = parsed.get(str(row["raybet_match_id"]))
        if teams is None:
            continue
        for team in teams:
            matches: set[int] = set()
            for name in team["names"]:
                matches.update(canonical_by_name.get(str(name), set()))
            if len(matches) == 1:
                candidates[team["provider_id"]].update(matches)
    return {
        provider_id: next(iter(canonical_ids))
        for provider_id, canonical_ids in candidates.items()
        if len(canonical_ids) == 1
    }


def _positive_int(value: object) -> int | None:
    if type(value) is int and value > 0:
        return value
    if isinstance(value, str) and value.isdigit() and int(value) > 0:
        return int(value)
    return None
