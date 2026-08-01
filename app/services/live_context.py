from __future__ import annotations

from datetime import UTC, datetime
from typing import Protocol

from app.domain.draft import DraftVersion
from app.domain.live_context import (
    ContextReadiness,
    GameStateContext,
    InputReference,
    LiveMatchContext,
)
from app.domain.live_state import GameStateSnapshot
from app.domain.matches import StoredMatchDetail
from app.domain.odds import OddsGroup
from app.domain.rosh import RoshAnalysis
from app.domain.streams import StreamStatus
from app.domain.teams import ProviderTeamPair
from app.domain.vision import VisionObservation

ODDS_FRESHNESS_SECONDS = 120
STREAM_FRESHNESS_SECONDS = 120
GAME_STATE_FRESHNESS_SECONDS = 30


class ContextMatchReader(Protocol):
    def get_detail(
        self, match_id: str, *, as_of: datetime
    ) -> StoredMatchDetail | None: ...


class ContextOddsReader(Protocol):
    def latest_complete_group_for_period(
        self, match_id: str, *, period: str, as_of: datetime
    ) -> OddsGroup | None: ...


class ContextDraftReader(Protocol):
    def latest_locked(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> DraftVersion | None: ...


class ContextManualStateReader(Protocol):
    def latest_manual(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> GameStateSnapshot | None: ...


class ContextVisionReader(Protocol):
    def latest_accepted(
        self, match_id: str, map_number: int, *, as_of: datetime
    ) -> VisionObservation | None: ...


class ContextStreamReader(Protocol):
    def latest(self, match_id: str, *, as_of: datetime) -> StreamStatus | None: ...


class ContextRoshReader(Protocol):
    def latest_for_draft(
        self,
        match_id: str,
        map_number: int,
        draft_version: int,
        *,
        as_of: datetime,
    ) -> RoshAnalysis | None: ...


class ContextTeamIdentityReader(Protocol):
    def latest_pair_for_raybet(
        self,
        raybet_team_one_id: int,
        raybet_team_two_id: int,
        *,
        as_of: datetime,
    ) -> ProviderTeamPair | None: ...


class ContextMatchNotFoundError(LookupError):
    pass


class LiveMatchContextBuilder:
    def __init__(
        self,
        matches: ContextMatchReader,
        odds: ContextOddsReader,
        drafts: ContextDraftReader,
        manual_states: ContextManualStateReader,
        vision: ContextVisionReader,
        streams: ContextStreamReader,
        teams: ContextTeamIdentityReader,
        rosh: ContextRoshReader | None = None,
    ) -> None:
        self._matches = matches
        self._odds = odds
        self._drafts = drafts
        self._manual_states = manual_states
        self._vision = vision
        self._streams = streams
        self._teams = teams
        self._rosh = rosh

    def build(
        self, match_id: str, map_number: int, *, as_of: datetime | None = None
    ) -> LiveMatchContext:
        effective = as_of or datetime.now(UTC)
        if effective.utcoffset() is None:
            raise ValueError("as_of must be timezone-aware")
        if not 1 <= map_number <= 5:
            raise ValueError("context.map_invalid")
        effective = effective.astimezone(UTC)
        stored = self._matches.get_detail(match_id, as_of=effective)
        if stored is None:
            raise ContextMatchNotFoundError(match_id)
        if stored.match.best_of is not None and map_number > stored.match.best_of:
            raise ValueError("context.map_not_in_series")
        team_pair = self._team_pair(stored, as_of=effective)
        odds = self._odds.latest_complete_group_for_period(
            match_id, period=f"map_{map_number}", as_of=effective
        )
        draft = self._drafts.latest_locked(match_id, map_number, as_of=effective)
        manual = self._manual_states.latest_manual(
            match_id, map_number, as_of=effective
        )
        vision = self._vision.latest_accepted(match_id, map_number, as_of=effective)
        game_state = self._game_state(manual, vision)
        stream = self._streams.latest(match_id, as_of=effective)
        rosh = (
            self._rosh.latest_for_draft(
                match_id, map_number, draft.version, as_of=effective
            )
            if self._rosh is not None and draft is not None
            else None
        )
        readiness = self._readiness(
            stored,
            team_pair,
            odds,
            draft,
            game_state,
            stream,
            rosh,
            as_of=effective,
        )
        return LiveMatchContext(
            match=stored.match,
            map_number=map_number,
            teams=team_pair,
            draft=draft,
            game_state=game_state,
            odds=odds,
            rosh=rosh,
            stream=stream,
            readiness=readiness,
            input_references=self._references(
                stored, team_pair, odds, draft, game_state, stream, rosh
            ),
            as_of=effective,
        )

    def _team_pair(
        self, stored: StoredMatchDetail, *, as_of: datetime
    ) -> ProviderTeamPair | None:
        team_one = stored.match.raybet_team_one_id
        team_two = stored.match.raybet_team_two_id
        if team_one is None or team_two is None:
            return None
        return self._teams.latest_pair_for_raybet(team_one, team_two, as_of=as_of)

    @staticmethod
    def _game_state(
        manual: GameStateSnapshot | None,
        vision: VisionObservation | None,
    ) -> GameStateContext | None:
        if manual is not None:
            return GameStateContext(
                manual.game_time_seconds,
                manual.radiant_networth,
                manual.dire_networth,
                manual.radiant_kills,
                manual.dire_kills,
                None,
                1.0,
                "manual_correction",
                manual.captured_at,
                f"live_game_snapshots:{manual.snapshot_id}",
            )
        if vision is None:
            return None
        state = vision.state
        radiant_networth = state.radiant_networth
        dire_networth = state.dire_networth
        if radiant_networth is None or dire_networth is None:
            raise ValueError("vision.accepted_exact_networth_required")
        return GameStateContext(
            state.game_time_seconds,
            radiant_networth,
            dire_networth,
            state.radiant_kills,
            state.dire_kills,
            state.is_paused,
            state.confidence,
            "vision",
            vision.captured_at,
            f"vision_observations_v2:{vision.observation_id}",
        )

    @staticmethod
    def _readiness(
        stored: StoredMatchDetail,
        teams: ProviderTeamPair | None,
        odds: OddsGroup | None,
        draft: DraftVersion | None,
        game_state: GameStateContext | None,
        stream: StreamStatus | None,
        rosh: RoshAnalysis | None,
        *,
        as_of: datetime,
    ) -> ContextReadiness:
        blockers: list[str] = []
        match_state = "ready"
        if (
            not stored.match.team_one
            or not stored.match.team_two
            or not stored.match.status
        ):
            match_state = "blocked"
            blockers.append("match.core_fields_missing")
        teams_state = "ready"
        if (
            stored.match.raybet_team_one_id is None
            or stored.match.raybet_team_two_id is None
        ):
            teams_state = "missing"
            blockers.append("team.raybet_identity_missing")
        elif teams is None:
            teams_state = "missing"
            blockers.append("team.provider_mapping_missing")
        odds_state = "missing"
        if odds is None:
            blockers.append("odds.complete_group_missing")
        elif (as_of - odds.observed_at).total_seconds() > ODDS_FRESHNESS_SECONDS:
            odds_state = "stale"
            blockers.append("odds.stale")
        else:
            odds_state = "ready"
        draft_state = "ready" if draft is not None else "missing"
        if draft is None:
            blockers.append("draft.locked_missing")
        elif teams is not None:
            draft_team_ids = {slot.canonical_team_id for slot in draft.slots}
            mapped_team_ids = {
                teams.team_one.canonical_team_id,
                teams.team_two.canonical_team_id,
            }
            if draft_team_ids != mapped_team_ids:
                draft_state = "blocked"
                blockers.append("draft.team_mapping_conflict")
        game_state_readiness = "missing"
        if game_state is None:
            blockers.append("game_state.accepted_missing")
        elif (
            as_of - game_state.captured_at
        ).total_seconds() > GAME_STATE_FRESHNESS_SECONDS:
            game_state_readiness = "stale"
            blockers.append("game_state.stale")
        else:
            game_state_readiness = "ready"
        stream_state = "missing"
        if stream is None:
            blockers.append("stream.status_missing")
        elif not stream.available:
            stream_state = "blocked"
            blockers.append("stream.unavailable")
        elif (as_of - stream.observed_at).total_seconds() > STREAM_FRESHNESS_SECONDS:
            stream_state = "stale"
            blockers.append("stream.stale")
        else:
            stream_state = "ready"
        rosh_state = "ready" if rosh is not None else "missing"
        if rosh is None:
            blockers.append("rosh.analysis_missing")
        return ContextReadiness(
            match=match_state,
            teams=teams_state,
            odds=odds_state,
            stream=stream_state,
            draft=draft_state,
            game_state=game_state_readiness,
            rosh=rosh_state,
            strategy="ready" if not blockers else "blocked",
            blockers=tuple(blockers),
        )

    @staticmethod
    def _references(
        stored: StoredMatchDetail,
        teams: ProviderTeamPair | None,
        odds: OddsGroup | None,
        draft: DraftVersion | None,
        game_state: GameStateContext | None,
        stream: StreamStatus | None,
        rosh: RoshAnalysis | None,
    ) -> tuple[InputReference, ...]:
        references = [
            InputReference(
                "match",
                f"match_state_snapshots_v2:{stored.match.snapshot_id}",
                stored.match.updated_at,
            )
        ]
        if teams is not None:
            for identity in (teams.team_one, teams.team_two):
                references.append(
                    InputReference(
                        "team_identity",
                        f"team_identity_mappings_v2:{identity.mapping_id}",
                        identity.observed_at,
                    )
                )
        if odds is not None:
            references.append(
                InputReference(
                    "odds",
                    f"{odds.raybet_match_id}:{odds.odds_group_id}",
                    odds.observed_at,
                )
            )
        if draft is not None:
            references.append(
                InputReference(
                    "draft",
                    f"{draft.raybet_match_id}:{draft.map_number}:{draft.version}",
                    draft.created_at,
                )
            )
        if game_state is not None:
            references.append(
                InputReference(
                    "game_state", game_state.source_reference, game_state.captured_at
                )
            )
        if stream is not None:
            references.append(
                InputReference(
                    "stream",
                    f"{stream.raybet_match_id}:{stream.observed_at.isoformat()}",
                    stream.observed_at,
                )
            )
        if rosh is not None:
            references.append(
                InputReference(
                    "rosh",
                    f"rosh_analyses_v2:{rosh.analysis_id}",
                    rosh.analyzed_at,
                )
            )
        return tuple(references)
