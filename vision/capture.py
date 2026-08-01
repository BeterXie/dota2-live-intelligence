from __future__ import annotations

import hashlib
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol, cast

import cv2
import numpy as np


class _Capture(Protocol):
    def read(self) -> tuple[bool, np.ndarray | None]: ...

    def set(self, property_id: int, value: float) -> bool: ...

    def release(self) -> None: ...


@dataclass(frozen=True, slots=True)
class CapturedFrame:
    image: np.ndarray
    captured_at: datetime
    sequence: int
    sha256: str


class VisionCaptureError(RuntimeError):
    def __init__(self, error_code: str) -> None:
        super().__init__(error_code)
        self.error_code = error_code


class HLSStreamCapture:
    def __init__(
        self,
        url: str,
        *,
        capture_factory: Callable[[str], _Capture] | None = None,
        reconnect_delay_seconds: float = 1.0,
        clock: Callable[[], datetime] | None = None,
        monotonic: Callable[[], float] | None = None,
        sleeper: Callable[[float], None] | None = None,
    ) -> None:
        if reconnect_delay_seconds < 0:
            raise ValueError("reconnect_delay_seconds must be non-negative")
        self._url = url
        self._capture_factory = capture_factory or cast(
            Callable[[str], _Capture], cv2.VideoCapture
        )
        self._reconnect_delay = reconnect_delay_seconds
        self._clock = clock or (lambda: datetime.now(UTC))
        self._monotonic = monotonic or time.monotonic
        self._sleeper = sleeper or time.sleep
        self._capture: _Capture | None = None
        self._sequence = 0

    def __enter__(self) -> HLSStreamCapture:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def close(self) -> None:
        if self._capture is not None:
            self._capture.release()
            self._capture = None

    def read(self, *, timeout_seconds: float = 20.0) -> CapturedFrame:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        deadline = self._monotonic() + timeout_seconds
        while self._monotonic() < deadline:
            if self._capture is None:
                self._open()
            assert self._capture is not None
            ok, image = self._capture.read()
            if ok and isinstance(image, np.ndarray) and image.size:
                captured_at = self._clock()
                if captured_at.utcoffset() is None:
                    raise ValueError("capture clock must be timezone-aware")
                self._sequence += 1
                return CapturedFrame(
                    image,
                    captured_at.astimezone(UTC),
                    self._sequence,
                    frame_sha256(image),
                )
            self.close()
            self._sleeper(self._reconnect_delay)
        raise VisionCaptureError("vision.frame_timeout")

    def _open(self) -> None:
        self.close()
        try:
            capture = self._capture_factory(self._url)
            capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception as error:
            raise VisionCaptureError("vision.stream_open_failed") from error
        self._capture = capture


def frame_sha256(image: np.ndarray) -> str:
    if image.ndim != 3 or image.size == 0:
        raise ValueError("vision.frame_invalid")
    digest = hashlib.sha256()
    digest.update(str(image.dtype).encode("ascii"))
    digest.update(b"|")
    digest.update(",".join(str(value) for value in image.shape).encode("ascii"))
    digest.update(b"|")
    digest.update(np.ascontiguousarray(image).tobytes())
    return digest.hexdigest()
