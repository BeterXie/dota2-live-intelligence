from __future__ import annotations

from collections.abc import Callable, Mapping, MutableMapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol, cast
from urllib.parse import urlsplit, urlunsplit

from curl_cffi import requests

DEFAULT_OPENDOTA_BASE_URL = "https://api.opendota.com/api"


class _Response(Protocol):
    status_code: int

    def json(self) -> object: ...


class _Session(Protocol):
    headers: MutableMapping[str, str]

    def get(self, url: str, *, timeout: float) -> _Response: ...
    def close(self) -> None: ...


@dataclass(frozen=True, slots=True)
class OpenDotaResponse:
    payload: object
    received_at: datetime


class OpenDotaClientError(RuntimeError):
    def __init__(self, error_code: str, *, retryable: bool) -> None:
        super().__init__(error_code)
        self.error_code = error_code
        self.retryable = retryable


def _safe_base_url(value: str) -> str:
    parsed = urlsplit(value.strip())
    if (
        parsed.scheme != "https"
        or parsed.hostname is None
        or parsed.username is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("OPENDOTA_BASE_URL must be a credential-free HTTPS URL")
    return urlunsplit(("https", parsed.netloc, parsed.path.rstrip("/"), "", ""))


class OpenDotaClient:
    def __init__(
        self,
        *,
        base_url: str = DEFAULT_OPENDOTA_BASE_URL,
        timeout_seconds: float = 15,
        session: _Session | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._base_url = _safe_base_url(base_url)
        self._timeout = timeout_seconds
        self._clock = clock or (lambda: datetime.now(UTC))
        self._owns_session = session is None
        self._session = session or cast(_Session, requests.Session())
        self._session.headers.update({"Accept": "application/json"})

    def close(self) -> None:
        if self._owns_session:
            self._session.close()

    def __enter__(self) -> OpenDotaClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _get(self, path: str) -> OpenDotaResponse:
        try:
            response = self._session.get(
                f"{self._base_url}/{path.lstrip('/')}", timeout=self._timeout
            )
        except requests.errors.RequestsError as error:
            raise OpenDotaClientError(
                "opendota.transport_error", retryable=True
            ) from error
        if not 200 <= response.status_code < 300:
            raise OpenDotaClientError(
                "opendota.http_error",
                retryable=response.status_code == 429 or response.status_code >= 500,
            )
        try:
            payload = response.json()
        except (TypeError, ValueError) as error:
            raise OpenDotaClientError(
                "opendota.invalid_json", retryable=False
            ) from error
        observed_at = self._clock()
        if observed_at.utcoffset() is None:
            raise ValueError("OpenDota client clock must be timezone-aware")
        return OpenDotaResponse(payload, observed_at.astimezone(UTC))

    def team_matches(self, team_id: int) -> OpenDotaResponse:
        if team_id <= 0:
            raise ValueError("team_id must be positive")
        response = self._get(f"teams/{team_id}/matches")
        if not isinstance(response.payload, list):
            raise OpenDotaClientError("opendota.team_matches_invalid", retryable=False)
        return response

    def match(self, match_id: int) -> OpenDotaResponse:
        if match_id <= 0:
            raise ValueError("match_id must be positive")
        response = self._get(f"matches/{match_id}")
        if not isinstance(response.payload, Mapping):
            raise OpenDotaClientError("opendota.match_invalid", retryable=False)
        return response
