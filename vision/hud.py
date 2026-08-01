from __future__ import annotations

import re
from typing import Literal, Protocol, cast

import cv2
import numpy as np

from app.domain.vision import VisionRecognizedState
from vision.layouts import STANDARD_DOTA_HUD, BroadcastLayout, NormalizedRegion


class _Ocr(Protocol):
    def __call__(
        self, image: np.ndarray, **kwargs: object
    ) -> tuple[object, object]: ...


class HudRecognizer:
    def __init__(
        self,
        layout: BroadcastLayout = STANDARD_DOTA_HUD,
        *,
        ocr: _Ocr | None = None,
        use_ocr: bool = True,
    ) -> None:
        self._layout = layout
        self._templates = _render_templates()
        self._ocr = ocr
        if self._ocr is None and use_ocr:
            try:
                from rapidocr_onnxruntime import RapidOCR

                self._ocr = cast(_Ocr, RapidOCR())
            except ImportError:
                self._ocr = None

    def read(self, image: np.ndarray) -> VisionRecognizedState | None:
        if image.ndim != 3 or image.size == 0 or _nonblack_ratio(image) < 0.08:
            return None
        if self._has_replay_marker(image):
            return None
        clock = self._read_clock(image)
        advantage = self._read_advantage(image)
        if clock is None or clock[0] < 0 or advantage is None:
            return None
        radiant = self._read_number(image, self._layout.radiant_kills, maximum=500)
        dire = self._read_number(image, self._layout.dire_kills, maximum=500)
        kill_confidences = [
            reading[1] for reading in (radiant, dire) if reading is not None
        ]
        confidence = min(
            clock[1],
            advantage[3],
            *(kill_confidences or [1.0]),
        )
        return VisionRecognizedState(
            game_time_seconds=clock[0],
            radiant_networth=None,
            dire_networth=None,
            radiant_kills=radiant[0] if radiant is not None else None,
            dire_kills=dire[0] if dire is not None else None,
            is_paused=None,
            confidence=confidence,
            networth_advantage_side=advantage[0],
            networth_advantage_min=advantage[1],
            networth_advantage_max=advantage[2],
        )

    def _has_replay_marker(self, image: np.ndarray) -> bool:
        if self._ocr is None:
            return False
        readings = self._ocr_readings(
            self._layout.broadcast_status.crop(image), detection=True
        )
        return any(
            confidence >= 0.8
            and ("replay" in text.casefold() or "highlights" in text.casefold())
            for text, confidence in readings
        )

    def _read_clock(self, image: np.ndarray) -> tuple[int, float] | None:
        crop = self._layout.clock.crop(image)
        if self._ocr is not None:
            for text, confidence in self._ocr_readings(crop, detection=False):
                parsed = _parse_clock(text)
                if parsed is not None:
                    return parsed, confidence
        digits = _template_digits(crop, self._templates, minimum=3, maximum=4)
        if digits is None:
            return None
        parsed = _parse_clock(digits[0])
        return (parsed, digits[1]) if parsed is not None else None

    def _read_number(
        self, image: np.ndarray, region: NormalizedRegion, *, maximum: int
    ) -> tuple[int, float] | None:
        crop = region.crop(image)
        if self._ocr is not None:
            for text, confidence in self._ocr_readings(crop, detection=False):
                parsed = _parse_number(text, maximum=maximum)
                if parsed is not None:
                    return parsed, confidence
        digits = _template_digits(crop, self._templates, minimum=1, maximum=3)
        if digits is None:
            return None
        parsed = _parse_number(digits[0], maximum=maximum)
        return (parsed, digits[1]) if parsed is not None else None

    def _read_advantage(
        self, image: np.ndarray
    ) -> tuple[Literal["radiant", "dire"], int, int, float] | None:
        if self._ocr is None:
            return None
        readings: list[tuple[Literal["radiant", "dire"], int, int, float]] = []
        regions: tuple[tuple[Literal["radiant", "dire"], NormalizedRegion], ...] = (
            ("radiant", self._layout.radiant_advantage),
            ("dire", self._layout.dire_advantage),
        )
        for side, region in regions:
            for text, confidence in self._ocr_readings(
                region.crop(image), detection=False
            ):
                bucket = _parse_advantage(text)
                if bucket is not None:
                    readings.append((side, bucket[0], bucket[1], confidence))
        sides = {reading[0] for reading in readings}
        if len(sides) != 1:
            return None
        return max(readings, key=lambda reading: reading[3])

    def _ocr_readings(
        self, image: np.ndarray, *, detection: bool
    ) -> tuple[tuple[str, float], ...]:
        assert self._ocr is not None
        enlarged = cv2.resize(image, None, fx=8, fy=8, interpolation=cv2.INTER_CUBIC)
        gray = cv2.cvtColor(enlarged, cv2.COLOR_BGR2GRAY)
        try:
            result, _ = (
                self._ocr(gray)
                if detection
                else self._ocr(gray, use_det=False, use_cls=False, use_rec=True)
            )
        except Exception:
            return ()
        if not isinstance(result, list):
            return ()
        readings: list[tuple[str, float]] = []
        for item in result:
            if not isinstance(item, (list, tuple)):
                continue
            if len(item) >= 3 and isinstance(item[1], str):
                text, confidence = item[1], item[2]
            elif len(item) >= 2 and isinstance(item[0], str):
                text, confidence = item[0], item[1]
            else:
                continue
            if isinstance(confidence, (int, float)) and not isinstance(
                confidence, bool
            ):
                readings.append((text, float(confidence)))
        return tuple(readings)


def _render_templates(size: tuple[int, int] = (24, 36)) -> dict[str, np.ndarray]:
    width, height = size
    templates: dict[str, np.ndarray] = {}
    for character in "0123456789":
        canvas = np.zeros((height, width), dtype=np.uint8)
        (text_width, text_height), _ = cv2.getTextSize(
            character, cv2.FONT_HERSHEY_SIMPLEX, 1.0, 2
        )
        cv2.putText(
            canvas,
            character,
            ((width - text_width) // 2, (height + text_height) // 2),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.0,
            (255.0,),
            2,
            cv2.LINE_AA,
        )
        templates[character] = canvas
    return templates


def _template_digits(
    image: np.ndarray,
    templates: dict[str, np.ndarray],
    *,
    minimum: int,
    maximum: int,
) -> tuple[str, float] | None:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    _, binary = cv2.threshold(gray, 175, 255, cv2.THRESH_BINARY)
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for contour in contours:
        x, y, width, height = cv2.boundingRect(contour)
        if height >= binary.shape[0] * 0.2 and width >= 2:
            boxes.append((x, y, width, height))
    boxes.sort()
    boxes = [box for box in boxes if box[2] > box[3] * 0.25]
    if not minimum <= len(boxes) <= maximum:
        return None
    digits: list[str] = []
    scores: list[float] = []
    for x, y, width, height in boxes:
        glyph = cv2.resize(
            binary[y : y + height, x : x + width],
            (24, 36),
            interpolation=cv2.INTER_AREA,
        )
        digit, score = max(
            (
                (
                    character,
                    float(
                        cv2.matchTemplate(glyph, template, cv2.TM_CCOEFF_NORMED)[0, 0]
                    ),
                )
                for character, template in templates.items()
            ),
            key=lambda value: value[1],
        )
        digits.append(digit)
        scores.append(score)
    return "".join(digits), float(np.mean(scores))


def _parse_clock(value: str) -> int | None:
    compact = re.sub(r"[^0-9-]", "", value)
    negative = compact.startswith("-")
    digits = compact.removeprefix("-")
    if len(digits) not in {3, 4}:
        return None
    minutes, seconds = int(digits[:-2]), int(digits[-2:])
    if seconds >= 60:
        return None
    total = minutes * 60 + seconds
    return -total if negative else total


def _parse_number(value: str, *, maximum: int) -> int | None:
    digits = re.sub(r"[^0-9]", "", value)
    if not 1 <= len(digits) <= 3:
        return None
    number = int(digits)
    return number if number <= maximum else None


def _parse_advantage(value: str) -> tuple[int, int] | None:
    normalized = value.casefold().replace(" ", "").replace(",", "")
    match = re.search(r"(<)?(\d{1,3})k", normalized)
    if match is None:
        return None
    bucket = int(match.group(2))
    if match.group(1) is not None:
        return (0, 999) if bucket == 1 else None
    return (bucket * 1000, (bucket + 1) * 1000 - 1) if 1 <= bucket <= 500 else None


def _nonblack_ratio(image: np.ndarray, threshold: int = 20) -> float:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    return float((gray > threshold).mean())
