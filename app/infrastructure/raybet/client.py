"""Read-only RayBet transport with safe, narrow response errors."""

from __future__ import annotations

from collections.abc import Callable, Mapping, MutableMapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol, cast
from urllib.parse import urlsplit, urlunsplit

from curl_cffi import requests

DEFAULT_RAYBET_BASE_URL = "https://cfinfo.365raylinks.com/v2"
RAYBET_SITE_URL = "https://www.ray086.com/"
PREMATCH_MATCH_TYPES = (3,)
LIVE_MATCH_TYPES = (1, 2)
OPEN_MATCH_TYPES = LIVE_MATCH_TYPES + PREMATCH_MATCH_TYPES


class _Response(Protocol):
    status_code: int

    def json(self) -> object: ...


class _Session(Protocol):
    headers: MutableMapping[str, str]

    def get(
        self,
        url: str,
        *,
        params: dict[str, int | str],
        timeout: float,
    ) -> _Response: ...

    def close(self) -> None: ...


@dataclass(frozen=True, slots=True)
class RayBetMatchPage:
    rows: tuple[object, ...]
    received_at: datetime


@dataclass(frozen=True, slots=True)
class RayBetOddsResponse:
    result: Mapping[str, object] | None
    received_at: datetime


class RayBetClientError(RuntimeError):
    """A transport/provider failure safe to expose in structured logs."""

    def __init__(
        self,
        error_code: str,
        *,
        retryable: bool,
        http_status: int | None = None,
        provider_code: int | None = None,
    ) -> None:
        super().__init__(error_code)
        self.error_code = error_code
        self.retryable = retryable
        self.http_status = http_status
        self.provider_code = provider_code


def _safe_base_url(value: str) -> str:
    try:
        parsed = urlsplit(value.strip())
    except ValueError as error:
        raise ValueError("RAYBET_BASE_URL is invalid") from error
    if (
        parsed.scheme.casefold() != "https"
        or parsed.hostname is None
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("RAYBET_BASE_URL must be a credential-free HTTPS origin")
    hostname = parsed.hostname.casefold()
    netloc = hostname if parsed.port is None else f"{hostname}:{parsed.port}"
    return urlunsplit(("https", netloc, parsed.path.rstrip("/"), "", ""))


class RayBetClient:
    def __init__(
        self,
        *,
        base_url: str = DEFAULT_RAYBET_BASE_URL,
        timeout_seconds: float = 10.0,
        session: _Session | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self._base_url = _safe_base_url(base_url)
        self._timeout_seconds = timeout_seconds
        self._clock = clock or (lambda: datetime.now(UTC))
        self._owns_session = session is None
        self._session = session or cast(
            _Session, requests.Session(impersonate="chrome120")
        )
        self._session.headers.update(
            {
                "User-Agent": "Mozilla/5.0",
                "Accept": "application/json, text/plain, */*",
                "Origin": "https://www.ray086.com",
                "Referer": RAYBET_SITE_URL,
            }
        )

    def close(self) -> None:
        if self._owns_session:
            self._session.close()

    def __enter__(self) -> RayBetClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _request(
        self, path: str, params: dict[str, int | str]
    ) -> tuple[dict[str, object], datetime]:
        try:
            response = self._session.get(
                f"{self._base_url}/{path.lstrip('/')}",
                params=params,
                timeout=self._timeout_seconds,
            )
        except requests.errors.RequestsError as error:
            raise RayBetClientError(
                "raybet_transport_error", retryable=True
            ) from error
        received_at = self._clock()
        if received_at.utcoffset() is None:
            raise ValueError("RayBet client clock must be timezone-aware")
        status = response.status_code
        if not 200 <= status < 300:
            raise RayBetClientError(
                "raybet_http_error",
                retryable=status == 429 or status >= 500,
                http_status=status,
            )
        try:
            payload = response.json()
        except (TypeError, ValueError) as error:
            raise RayBetClientError(
                "raybet_invalid_json", retryable=False, http_status=status
            ) from error
        if not isinstance(payload, dict):
            raise RayBetClientError(
                "raybet_invalid_envelope", retryable=False, http_status=status
            )
        provider_code = payload.get("code")
        if type(provider_code) is not int or provider_code != 200:
            normalized_code = provider_code if type(provider_code) is int else None
            raise RayBetClientError(
                "raybet_provider_error",
                retryable=(
                    normalized_code == 429
                    or (normalized_code is not None and normalized_code >= 500)
                ),
                http_status=status,
                provider_code=normalized_code,
            )
        return payload, received_at.astimezone(UTC)

    def match_page(self, match_type: int, page: int) -> RayBetMatchPage:
        if match_type not in OPEN_MATCH_TYPES:
            raise ValueError("unsupported RayBet match type")
        if page <= 0:
            raise ValueError("page must be positive")
        payload, received_at = self._request(
            "/match", {"match_type": match_type, "page": page}
        )
        rows = payload.get("result")
        if not isinstance(rows, list):
            raise RayBetClientError(
                "raybet_invalid_match_page", retryable=False
            )
        return RayBetMatchPage(tuple(rows), received_at)

    def match_odds(self, match_id: str) -> RayBetOddsResponse:
        if not match_id.isdigit():
            raise ValueError("match_id must be numeric")
        payload, received_at = self._request("/odds", {"match_id": match_id})
        result = payload.get("result")
        if result is None:
            return RayBetOddsResponse(None, received_at)
        if not isinstance(result, Mapping):
            raise RayBetClientError("raybet_invalid_odds_response", retryable=False)
        observed_id = str(result.get("id") or "")
        if observed_id != match_id:
            raise RayBetClientError("raybet_odds_identity_mismatch", retryable=False)
        return RayBetOddsResponse(result, received_at)
