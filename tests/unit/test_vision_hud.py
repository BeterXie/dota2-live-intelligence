from __future__ import annotations

from datetime import UTC, datetime

import numpy as np

from app.domain.vision import VisionRecognizedState
from vision.capture import HLSStreamCapture, frame_sha256
from vision.hud import HudRecognizer
from vision.tracking import VisionConfirmationTracker

NOW = datetime(2026, 8, 1, 17, tzinfo=UTC)


class Capture:
    def __init__(self, image: np.ndarray) -> None:
        self.image = image
        self.released = False

    def read(self) -> tuple[bool, np.ndarray | None]:
        return True, self.image

    def set(self, property_id: int, value: float) -> bool:
        return True

    def release(self) -> None:
        self.released = True


class Ocr:
    def __init__(self, *, replay: bool = False) -> None:
        self.calls = 0
        self.replay = replay

    def __call__(self, image: np.ndarray, **kwargs: object) -> tuple[object, object]:
        self.calls += 1
        if self.calls == 1:
            result = [[[[0, 0]], "REPLAY", 0.99]] if self.replay else []
        else:
            result = {
                2: [["12:34", 0.98]],
                3: [["11k", 0.97]],
                4: [],
                5: [["12", 0.96]],
                6: [["3", 0.95]],
            }.get(self.calls, [])
        return result, None


def _bucket_state(seconds: int) -> VisionRecognizedState:
    return VisionRecognizedState(
        seconds,
        None,
        None,
        12,
        3,
        None,
        0.95,
        "radiant",
        11_000,
        11_999,
    )


def test_capture_digest_depends_on_frame_content_not_signed_url() -> None:
    image = np.full((20, 30, 3), 200, dtype=np.uint8)
    first_url = "https://play.ehome.gg/live.m3u8?sig=redacted-a"
    second_url = "https://play.ehome.gg/live.m3u8?sig=redacted-b"
    first = HLSStreamCapture(
        first_url,
        capture_factory=lambda _url: Capture(image),
        clock=lambda: NOW,
        monotonic=iter((0.0, 0.0)).__next__,
    ).read(timeout_seconds=1)
    second_capture = HLSStreamCapture(
        second_url,
        capture_factory=lambda _url: Capture(image),
        clock=lambda: NOW,
        monotonic=iter((0.0, 0.0)).__next__,
    )
    second = second_capture.read(timeout_seconds=1)

    assert first.sha256 == second.sha256 == frame_sha256(image)
    assert first_url not in repr(first)
    assert second_url not in repr(second_capture)


def test_hud_recognizer_returns_clock_kills_and_bucket_without_totals() -> None:
    image = np.full((1080, 1920, 3), 80, dtype=np.uint8)
    reading = HudRecognizer(ocr=Ocr()).read(image)

    assert reading is not None
    assert reading.game_time_seconds == 12 * 60 + 34
    assert reading.radiant_kills == 12 and reading.dire_kills == 3
    assert reading.radiant_networth is None and reading.dire_networth is None
    assert reading.networth_advantage_side == "radiant"
    assert reading.networth_advantage_min == 11_000
    assert reading.networth_advantage_max == 11_999
    assert reading.is_paused is None
    assert reading.confidence == 0.95


def test_black_or_replay_frame_does_not_become_game_state() -> None:
    recognizer = HudRecognizer(ocr=Ocr())
    assert recognizer.read(np.zeros((100, 200, 3), dtype=np.uint8)) is None
    assert (
        HudRecognizer(ocr=Ocr(replay=True)).read(
            np.full((1080, 1920, 3), 80, dtype=np.uint8)
        )
        is None
    )


def test_confirmation_never_infers_pause_from_a_repeated_clock() -> None:
    tracker = VisionConfirmationTracker(confirmations=2)

    assert tracker.update(_bucket_state(100)) is None
    confirmed = tracker.update(_bucket_state(101))
    repeated = tracker.update(_bucket_state(101))

    assert confirmed is not None and confirmed.is_paused is None
    assert repeated is not None and repeated.is_paused is None
