from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Literal, Protocol

from app.domain.draft import DraftVersion
from app.domain.matches import MatchSummary, StoredMatchDetail
from app.domain.postmatch import (
    CoreMapResult,
    OpenDotaIdentity,
    OpenDotaMatchObservation,
    PostmatchResult,
    parse_raybet_map_final,
)
from app.domain.teams import ProviderTeamPair
from app.infrastructure.database import build_engine, create_session_factory
from app.infrastructure.database.repositories import (
    DraftRepository,
    HealthRepository,
    MatchRepository,
    PostmatchRepository,
    TeamIdentityRepository,
)
from app.infrastructure.database.schema_preflight import run_preflight
from app.infrastructure.opendota import (
    DEFAULT_OPENDOTA_BASE_URL,
    OpenDotaClient,
    OpenDotaResponse,
    normalize_exact_match,
)
from app.infrastructure.raybet import DEFAULT_RAYBET_BASE_URL, RayBetClient
from app.infrastructure.raybet.client import RayBetOddsResponse
from app.settings import SettingsError
from workers.health import WorkerHealthReporter, WorkerLease

logger = logging.getLogger(__name__)


class MatchReader(Protocol):
    def get_detail(
        self, match_id: str, *, as_of: datetime
    ) -> StoredMatchDetail | None: ...


class DraftReader(Protocol):
    def latest_locked(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> DraftVersion | None: ...


class TeamIdentityReader(Protocol):
    def latest_pair_for_raybet(
        self,
        raybet_team_one_id: int,
        raybet_team_two_id: int,
        *,
        as_of: datetime,
    ) -> ProviderTeamPair | None: ...


class PostmatchStore(Protocol):
    def pending_candidates(self, *, limit: int) -> tuple[tuple[str, int], ...]: ...
    def find_exact_core_result(
        self, match: MatchSummary, draft: DraftVersion, teams: ProviderTeamPair
    ) -> CoreMapResult | None: ...
    def resolve_opendota_identity(
        self, match: MatchSummary, teams: ProviderTeamPair
    ) -> OpenDotaIdentity | None: ...
    def insert_core_match(
        self, observation: OpenDotaMatchObservation
    ) -> CoreMapResult: ...
    def record(self, result: PostmatchResult) -> PostmatchResult: ...
    def evaluate(self, result: PostmatchResult, *, evaluated_at: datetime) -> int: ...


class OddsClient(Protocol):
    def match_odds(self, match_id: str) -> RayBetOddsResponse: ...


class OpenDotaLookup(Protocol):
    def team_matches(self, team_id: int) -> OpenDotaResponse: ...
    def match(self, match_id: int) -> OpenDotaResponse: ...


@dataclass(frozen=True, slots=True)
class PostmatchSummary:
    candidates: int = 0
    confirmed: int = 0
    pending: int = 0
    conflicts: int = 0
    evaluations: int = 0
    errors: int = 0


def _log(event: str, **fields: object) -> None:
    logger.info(
        json.dumps(
            {"component": "postmatch_worker", "event": event, **fields},
            sort_keys=True,
            separators=(",", ":"),
        )
    )


class PostmatchWorker:
    def __init__(
        self,
        matches: MatchReader,
        drafts: DraftReader,
        teams: TeamIdentityReader,
        store: PostmatchStore,
        client: OddsClient,
        opendota: OpenDotaLookup | None = None,
        *,
        match_limit: int = 100,
        clock: Callable[[], datetime] | None = None,
        candidate_limit: int = 20,
    ) -> None:
        self._matches = matches
        self._drafts = drafts
        self._teams = teams
        self._store = store
        self._client = client
        self._opendota = opendota
        self._match_limit = match_limit
        self._clock = clock or (lambda: datetime.now(UTC))
        self._candidate_limit = candidate_limit

    def collect_once(self) -> PostmatchSummary:
        now = self._clock()
        candidates = self._store.pending_candidates(limit=self._match_limit)
        confirmed = pending = conflicts = evaluations = errors = 0
        for match_id, map_number in candidates:
            try:
                status, count = self._process(match_id, map_number, now)
                evaluations += count
                if status == "confirmed":
                    confirmed += 1
                elif status == "conflict":
                    conflicts += 1
                else:
                    pending += 1
            except Exception as error:
                errors += 1
                _log(
                    "match_failed",
                    raybet_match_id=match_id,
                    map_number=map_number,
                    error_code=f"postmatch.{type(error).__name__}",
                    status="error",
                )
        summary = PostmatchSummary(
            len(candidates), confirmed, pending, conflicts, evaluations, errors
        )
        _log(
            "cycle_completed",
            **asdict(summary),
            status="degraded" if errors or conflicts else "ok",
        )
        return summary

    def _process(
        self, match_id: str, map_number: int, now: datetime
    ) -> tuple[str, int]:
        detail = self._matches.get_detail(match_id, as_of=now)
        draft = self._drafts.latest_locked(match_id, map_number, as_of=now)
        if (
            detail is None
            or draft is None
            or detail.match.raybet_team_one_id is None
            or detail.match.raybet_team_two_id is None
        ):
            return "pending", 0
        teams = self._teams.latest_pair_for_raybet(
            detail.match.raybet_team_one_id,
            detail.match.raybet_team_two_id,
            as_of=now,
        )
        if teams is None:
            return "pending", 0
        response = self._client.match_odds(match_id)
        if response.result is None:
            return "pending", 0
        final = parse_raybet_map_final(
            response.result,
            map_number,
            match_id=match_id,
            team_ids=(
                detail.match.raybet_team_one_id,
                detail.match.raybet_team_two_id,
            ),
            observed_at=response.received_at,
        )
        radiant_team = next(
            iter(
                {
                    slot.canonical_team_id
                    for slot in draft.slots
                    if slot.side == "radiant"
                }
            )
        )
        if radiant_team == teams.team_one.canonical_team_id:
            radiant_raybet_side = "team_one"
        elif radiant_team == teams.team_two.canonical_team_id:
            radiant_raybet_side = "team_two"
        else:
            return "pending", 0
        raybet_winner: Literal["radiant", "dire"] | None = None
        if final.winner_side is not None:
            raybet_winner = (
                "radiant" if final.winner_side == radiant_raybet_side else "dire"
            )
        core = (
            self._store.find_exact_core_result(detail.match, draft, teams)
            if final.status == "confirmed"
            else None
        )
        if core is None and final.status == "confirmed" and self._opendota is not None:
            core = self._fetch_opendota_result(detail.match, draft, teams)
        blockers = []
        if final.status != "confirmed":
            blockers.append(final.reason)
        if final.status == "confirmed" and core is None:
            blockers.append("postmatch.opendota_exact_result_missing")
        status: Literal["pending", "confirmed", "conflict"]
        winner_side: Literal["radiant", "dire"] | None = None
        if final.status == "conflict":
            status = "conflict"
        elif core is None:
            status = "pending"
        elif core.winner_side == raybet_winner:
            status = "confirmed"
            winner_side = core.winner_side
        else:
            status = "conflict"
        if core is not None and core.winner_side != raybet_winner:
            blockers.append("postmatch.source_winner_conflict")
        observed_at = (
            max(final.observed_at, core.observed_at)
            if core is not None
            else final.observed_at
        )
        input_payload = {
            "match_id": match_id,
            "map_number": map_number,
            "draft_version": draft.version,
            "raybet": final.evidence_hash,
            "opendota": core.evidence_hash if core else None,
            "status": status,
        }
        input_hash = hashlib.sha256(
            json.dumps(input_payload, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        result = self._store.record(
            PostmatchResult(
                None,
                match_id,
                map_number,
                draft.version,
                status,
                winner_side,
                raybet_winner,
                core.winner_side if core else None,
                core.dota_match_id if core else None,
                core.duration_seconds if core else None,
                core.radiant_kills if core else None,
                core.dire_kills if core else None,
                tuple(blockers),
                final.evidence_hash,
                core.evidence_hash if core else None,
                input_hash,
                observed_at,
            )
        )
        return status, self._store.evaluate(result, evaluated_at=now)

    def _fetch_opendota_result(
        self,
        match: MatchSummary,
        draft: DraftVersion,
        teams: ProviderTeamPair,
    ) -> CoreMapResult | None:
        if match.scheduled_at is None or self._opendota is None:
            return None
        identity = self._store.resolve_opendota_identity(match, teams)
        if identity is None:
            return None
        summaries = self._opendota.team_matches(
            identity.opendota_team_one_id
        ).payload
        if not isinstance(summaries, list):
            return None
        candidate_ids = []
        for summary in summaries:
            if not isinstance(summary, Mapping):
                continue
            match_id, start_time = summary.get("match_id"), summary.get("start_time")
            if (
                type(match_id) is int
                and type(start_time) is int
                and abs(start_time - int(match.scheduled_at.timestamp())) <= 21600
            ):
                candidate_ids.append(match_id)
        observations = []
        for match_id in candidate_ids[: self._candidate_limit]:
            response = self._opendota.match(match_id)
            if not isinstance(response.payload, Mapping):
                continue
            try:
                observations.append(
                    normalize_exact_match(
                        response.payload,
                        match=match,
                        draft=draft,
                        teams=teams,
                        identity=identity,
                        observed_at=response.received_at,
                    )
                )
            except ValueError:
                continue
        if len(observations) > 1:
            raise ValueError("postmatch.opendota_identity_ambiguous")
        return self._store.insert_core_match(observations[0]) if observations else None


def _positive_float(value: str) -> float:
    parsed = float(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("value must be positive")
    return parsed


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("value must be positive")
    return parsed


def parse_args(
    argv: Sequence[str] | None = None, *, environ: Mapping[str, str] | None = None
) -> argparse.Namespace:
    source = os.environ if environ is None else environ
    parser = argparse.ArgumentParser(
        description="Reconcile post-match results and evaluate recommendations"
    )
    parser.add_argument("--once", action="store_true")
    parser.add_argument(
        "--interval",
        type=_positive_float,
        default=_positive_float(source.get("POSTMATCH_POLL_INTERVAL_SECONDS", "60")),
    )
    parser.add_argument(
        "--opendota-timeout",
        type=_positive_float,
        default=_positive_float(source.get("OPENDOTA_REQUEST_TIMEOUT_SECONDS", "15")),
    )
    parser.add_argument(
        "--opendota-base-url",
        default=source.get("OPENDOTA_BASE_URL", DEFAULT_OPENDOTA_BASE_URL),
    )
    parser.add_argument(
        "--candidate-limit",
        type=_positive_int,
        default=_positive_int(source.get("POSTMATCH_OPENDOTA_CANDIDATE_LIMIT", "20")),
    )
    parser.add_argument(
        "--match-limit",
        type=_positive_int,
        default=_positive_int(source.get("POSTMATCH_MATCH_LIMIT", "100")),
    )
    parser.add_argument(
        "--timeout",
        type=_positive_float,
        default=_positive_float(source.get("RAYBET_REQUEST_TIMEOUT_SECONDS", "10")),
    )
    parser.add_argument(
        "--base-url", default=source.get("RAYBET_BASE_URL", DEFAULT_RAYBET_BASE_URL)
    )
    return parser.parse_args(argv)


def run(arguments: argparse.Namespace) -> int:
    try:
        engine = build_engine()
    except (SettingsError, ValueError):
        _log(
            "startup_failed",
            error_code="database_configuration_invalid",
            status="error",
        )
        return 2
    lease = WorkerLease.try_acquire(engine, "postmatch")
    if lease is None:
        _log("startup_failed", error_code="worker.already_running", status="error")
        engine.dispose()
        return 2
    try:
        report = run_preflight(engine)
        if not report.ready:
            _log(
                "startup_failed",
                error_code="database_preflight_failed",
                failed_checks=[
                    check.code for check in report.checks if check.status == "fail"
                ],
                status="error",
            )
            return 2
        factory = create_session_factory(engine)
        health = WorkerHealthReporter(HealthRepository(factory))
        with (
            RayBetClient(
                base_url=arguments.base_url, timeout_seconds=arguments.timeout
            ) as client,
            OpenDotaClient(
                base_url=arguments.opendota_base_url,
                timeout_seconds=arguments.opendota_timeout,
            ) as opendota,
        ):
            worker = PostmatchWorker(
                MatchRepository(factory),
                DraftRepository(factory),
                TeamIdentityRepository(factory),
                PostmatchRepository(factory),
                client,
                opendota,
                match_limit=arguments.match_limit,
                candidate_limit=arguments.candidate_limit,
            )
            while True:
                started = time.monotonic()
                summary = worker.collect_once()
                health.record(
                    "postmatch",
                    degraded=summary.errors > 0 or summary.conflicts > 0,
                    details=asdict(summary),
                )
                if arguments.once:
                    return 1 if summary.errors or summary.conflicts else 0
                time.sleep(max(0.0, arguments.interval - (time.monotonic() - started)))
    finally:
        lease.close()
        engine.dispose()


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    return run(parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
