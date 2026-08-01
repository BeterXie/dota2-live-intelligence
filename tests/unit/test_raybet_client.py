from __future__ import annotations

from datetime import UTC, datetime
from typing import cast

import pytest

from app.infrastructure.raybet.client import (
    RayBetClient,
    RayBetClientError,
    _Session,
)

NOW = datetime(2026, 8, 1, 12, 0, tzinfo=UTC)


class Response:
    def __init__(self, status_code: int, payload: object) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> object:
        return self._payload


class Session:
    def __init__(self, response: Response) -> None:
        self.headers: dict[str, str] = {}
        self.response = response
        self.calls: list[tuple[str, dict[str, int], float]] = []

    def get(
        self,
        url: str,
        *,
        params: dict[str, int],
        timeout: float,
    ) -> Response:
        self.calls.append((url, params, timeout))
        return self.response

    def close(self) -> None:
        raise AssertionError("injected session must not be closed")


def test_match_page_validates_envelope_without_retaining_payload() -> None:
    session = Session(Response(200, {"code": 200, "result": [{"id": "1001"}]}))
    client = RayBetClient(
        session=cast(_Session, session), timeout_seconds=4.0, clock=lambda: NOW
    )

    page = client.match_page(1, 2)

    assert page.rows == ({"id": "1001"},)
    assert page.received_at == NOW
    assert session.calls == [
        (
            "https://cfinfo.365raylinks.com/v2/match",
            {"match_type": 1, "page": 2},
            4.0,
        )
    ]


def test_http_failure_exposes_only_safe_status_metadata() -> None:
    client = RayBetClient(
        session=cast(_Session, Session(Response(503, {"secret": "payload"}))),
        clock=lambda: NOW,
    )

    with pytest.raises(RayBetClientError) as raised:
        client.match_page(1, 1)

    assert str(raised.value) == "raybet_http_error"
    assert raised.value.retryable
    assert raised.value.http_status == 503
    assert "payload" not in str(raised.value)


def test_null_odds_result_is_explicitly_unavailable() -> None:
    client = RayBetClient(
        session=cast(_Session, Session(Response(200, {"code": 200, "result": None}))),
        clock=lambda: NOW,
    )

    response = client.match_odds("1001")

    assert response.result is None
    assert response.received_at == NOW


def test_base_url_rejects_credentials_and_query_material() -> None:
    with pytest.raises(ValueError, match="credential-free HTTPS origin"):
        RayBetClient(base_url="https://user:token@example.com/v2?sig=secret")
