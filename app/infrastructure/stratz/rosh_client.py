from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from math import isfinite
from typing import Literal, Protocol, cast
from urllib.parse import urlsplit, urlunsplit

from curl_cffi import requests

from app.domain.draft import DraftVersion
from app.domain.rosh import RoshScoreResult
from app.infrastructure.stratz.scoring import (
    GraphQlRequest,
    build_player_highlights_request,
    build_rosh_query_requests,
    normalize_player_highlights,
    normalize_rosh_analysis,
    score_rosh_lineups,
)

STRATZ_GRAPHQL_ENDPOINT = "https://api.stratz.com/graphql"
ROSH_FORMULA_VERSION = "dematus-rosh-0e1e6651dd932055dee69c4fb44435774f619793"


class _Response(Protocol):
    status_code: int
    headers: Mapping[str, str]

    def json(self) -> object: ...


class _Post(Protocol):
    def __call__(
        self,
        url: str,
        *,
        json: Mapping[str, object],
        headers: Mapping[str, str],
        impersonate: str,
        timeout: float,
    ) -> _Response: ...


class StratzRoshError(RuntimeError):
    """A credential-free transport/provider failure for safe structured logs."""

    def __init__(
        self,
        error_code: str,
        *,
        retryable: bool,
        category: str,
        http_status: int | None = None,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(error_code)
        self.error_code = error_code
        self.retryable = retryable
        self.category = category
        self.http_status = http_status
        self.retry_after_seconds = retry_after_seconds


class StratzRoshClient:
    def __init__(
        self,
        token: str,
        *,
        endpoint: str = STRATZ_GRAPHQL_ENDPOINT,
        timeout_seconds: float = 10.0,
        max_attempts: int = 3,
        backoff_base_seconds: float = 1.0,
        backoff_cap_seconds: float = 8.0,
        post: _Post | None = None,
        clock: Callable[[], datetime] | None = None,
        sleeper: Callable[[float], None] | None = None,
    ) -> None:
        if not token.strip():
            raise ValueError("STRATZ_API_TOKEN is required")
        if timeout_seconds <= 0 or not isfinite(timeout_seconds):
            raise ValueError("timeout_seconds must be positive")
        if max_attempts <= 0:
            raise ValueError("max_attempts must be positive")
        if (
            backoff_base_seconds < 0
            or backoff_cap_seconds < 0
            or not isfinite(backoff_base_seconds)
            or not isfinite(backoff_cap_seconds)
        ):
            raise ValueError("backoff values must be non-negative")
        self._token = token.strip()
        self._endpoint = _safe_endpoint(endpoint)
        self._timeout_seconds = timeout_seconds
        self._max_attempts = max_attempts
        self._backoff_base_seconds = backoff_base_seconds
        self._backoff_cap_seconds = backoff_cap_seconds
        self._post = post or cast(_Post, requests.post)
        self._clock = clock or (lambda: datetime.now(UTC))
        self._sleeper = sleeper or time.sleep

    def analyze(self, draft: DraftVersion, *, as_of: datetime) -> RoshScoreResult:
        effective = _utc(as_of)
        slots = sorted(
            draft.slots,
            key=lambda slot: (0 if slot.side == "radiant" else 1, slot.position),
        )
        radiant = tuple(slot.hero_id for slot in slots if slot.side == "radiant")
        dire = tuple(slot.hero_id for slot in slots if slot.side == "dire")
        heroes = (*radiant, *dire)
        source_week = int(effective.timestamp())

        responses: dict[str, Mapping[str, object]] = {}
        response_hashes: dict[str, str] = {}
        for name, request in build_rosh_query_requests(heroes, source_week).items():
            response = self._request(request)
            responses[name] = response
            response_hashes[f"{name}_sha256"] = _canonical_hash(response)

        highlights = None
        player_ids = tuple(slot.player_id for slot in slots)
        if all(player_id is not None for player_id in player_ids):
            complete_player_ids = cast(tuple[int, ...], player_ids)
            request = build_player_highlights_request(heroes, complete_player_ids)
            try:
                player_response = self._request(request)
            except StratzRoshError:
                player_response = None
            if player_response is not None:
                response_hashes["player_highlights_sha256"] = _canonical_hash(
                    player_response
                )
                highlights = normalize_player_highlights(player_response)

        scored = score_rosh_lineups(
            radiant,
            dire,
            normalize_rosh_analysis(responses),
            player_highlights=highlights,
        )
        if scored.effective_score is None:
            raise StratzRoshError(
                "stratz_rosh_score_unavailable",
                retryable=False,
                category="invalid_response",
            )
        observed_at = max(effective, _utc(self._clock()))
        cache_week_start = _cache_week_start(effective)
        input_hash = _canonical_hash(
            {
                "match_id": draft.raybet_match_id,
                "map_number": draft.map_number,
                "draft_version": draft.version,
                "slots": [
                    {
                        "side": slot.side,
                        "position": slot.position,
                        "hero_id": slot.hero_id,
                        "player_id": slot.player_id,
                    }
                    for slot in slots
                ],
                "source_week": source_week,
                "formula_version": ROSH_FORMULA_VERSION,
            }
        )
        evidence = {
            "source": "stratz",
            "source_week": source_week,
            "cache_week_start": cache_week_start,
            "formula_version": ROSH_FORMULA_VERSION,
            "response_hashes": response_hashes,
            "scoring_mode": scored.scoring_mode,
            "player_coverage_count": scored.player_coverage_count,
            "input_hash": input_hash,
        }
        score = scored.effective_score
        advantage: Literal["radiant", "dire", "even", "unknown"] = (
            "radiant" if score > 0 else "dire" if score < 0 else "even"
        )
        return RoshScoreResult(
            relative_advantage_score=score,
            radiant_score=None,
            dire_score=None,
            advantage_side=advantage,
            confidence=max(0.0, min(1.0, scored.coverage)),
            scoring_mode=scored.scoring_mode,
            player_coverage_count=scored.player_coverage_count,
            source_week=source_week,
            cache_week_start=cache_week_start,
            source_observed_at=observed_at,
            factors=scored.factors,
            source_references=tuple(sorted(response_hashes.items())),
            formula_version=ROSH_FORMULA_VERSION,
            evidence_hash=_canonical_hash(evidence),
            input_hash=input_hash,
        )

    def _request(self, request: GraphQlRequest) -> Mapping[str, object]:
        body: Mapping[str, object] = {
            "operationName": request.operation_name,
            "query": request.query,
            "variables": dict(request.variables),
        }
        for attempt in range(self._max_attempts):
            try:
                response = self._post(
                    self._endpoint,
                    json=body,
                    headers={
                        "Authorization": f"Bearer {self._token}",
                        "Content-Type": "application/json",
                    },
                    impersonate="chrome120",
                    timeout=self._timeout_seconds,
                )
            except requests.errors.RequestsError as error:
                failure = StratzRoshError(
                    "stratz_transport_error",
                    retryable=True,
                    category="network_failure",
                )
                if attempt + 1 < self._max_attempts:
                    self._sleep(attempt, None)
                    continue
                raise failure from error
            status = response.status_code
            retry_after = _retry_after(response.headers)
            if status != 200:
                retryable = status == 429 or status >= 500
                category = (
                    "http_auth_failure"
                    if status in {401, 403}
                    else "http_429"
                    if status == 429
                    else "http_5xx"
                    if status >= 500
                    else "http_failure"
                )
                if retryable and attempt + 1 < self._max_attempts:
                    self._sleep(attempt, retry_after)
                    continue
                raise StratzRoshError(
                    "stratz_http_error",
                    retryable=retryable,
                    category=category,
                    http_status=status,
                    retry_after_seconds=retry_after,
                )
            try:
                payload = response.json()
            except (TypeError, ValueError) as error:
                raise StratzRoshError(
                    "stratz_invalid_json",
                    retryable=False,
                    category="invalid_json",
                    http_status=status,
                ) from error
            if not isinstance(payload, Mapping):
                raise StratzRoshError(
                    "stratz_invalid_response",
                    retryable=False,
                    category="invalid_response",
                    http_status=status,
                )
            errors = payload.get("errors")
            if errors:
                retryable, category = _graphql_policy(errors)
                if retryable and attempt + 1 < self._max_attempts:
                    self._sleep(attempt, retry_after)
                    continue
                raise StratzRoshError(
                    "stratz_graphql_error",
                    retryable=retryable,
                    category=category,
                    http_status=status,
                    retry_after_seconds=retry_after,
                )
            if not isinstance(payload.get("data"), Mapping):
                raise StratzRoshError(
                    "stratz_missing_data",
                    retryable=False,
                    category="invalid_response",
                    http_status=status,
                )
            return dict(payload)
        raise AssertionError("STRATZ retry loop exhausted")

    def _sleep(self, attempt: int, retry_after: float | None) -> None:
        backoff = min(
            self._backoff_base_seconds * (2**attempt), self._backoff_cap_seconds
        )
        self._sleeper(max(backoff, retry_after or 0.0))


def _safe_endpoint(value: str) -> str:
    try:
        parsed = urlsplit(value.strip())
    except ValueError as error:
        raise ValueError("STRATZ endpoint is invalid") from error
    if (
        parsed.scheme.casefold() != "https"
        or parsed.hostname != "api.stratz.com"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port is not None
        or parsed.path != "/graphql"
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("STRATZ endpoint must be https://api.stratz.com/graphql")
    return urlunsplit(("https", "api.stratz.com", "/graphql", "", ""))


def _cache_week_start(value: datetime) -> int:
    monday = (value - timedelta(days=value.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return int(monday.timestamp())


def _canonical_hash(value: object) -> str:
    encoded = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _retry_after(headers: Mapping[str, str]) -> float | None:
    raw = headers.get("Retry-After")
    try:
        value = float(raw) if raw is not None else None
    except (TypeError, ValueError, OverflowError):
        return None
    if value is None or value < 0 or value != value or value == float("inf"):
        return None
    return min(value, 60.0)


def _graphql_policy(errors: object) -> tuple[bool, str]:
    if not isinstance(errors, list) or not errors:
        return False, "graphql_failure"
    codes: list[str] = []
    for error in errors:
        extensions = error.get("extensions") if isinstance(error, Mapping) else None
        code = extensions.get("code") if isinstance(extensions, Mapping) else None
        if not isinstance(code, str):
            return False, "graphql_failure"
        codes.append(code.upper())
    if any(
        code in {"UNAUTHENTICATED", "FORBIDDEN", "PERMISSION_DENIED"} for code in codes
    ):
        return False, "graphql_auth_failure"
    retryable = {"RATE_LIMITED", "INTERNAL_SERVER_ERROR"}
    if any(code not in retryable for code in codes):
        return False, "graphql_failure"
    return (
        True,
        "graphql_rate_limited"
        if "RATE_LIMITED" in codes
        else "graphql_internal_server_error",
    )


def _utc(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise ValueError("as_of must be timezone-aware")
    return value.astimezone(UTC)
