from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np


@dataclass(frozen=True, slots=True)
class NormalizedRegion:
    left: float
    top: float
    right: float
    bottom: float

    def __post_init__(self) -> None:
        if not (0 <= self.left < self.right <= 1 and 0 <= self.top < self.bottom <= 1):
            raise ValueError("vision.region_invalid")

    def crop(self, image: np.ndarray) -> np.ndarray:
        if image.ndim != 3 or image.size == 0:
            raise ValueError("vision.frame_invalid")
        height, width = image.shape[:2]
        x1, x2 = int(self.left * width), int(self.right * width)
        y1, y2 = int(self.top * height), int(self.bottom * height)
        if x2 <= x1 or y2 <= y1:
            raise ValueError("vision.region_empty")
        return image[y1:y2, x1:x2]


@dataclass(frozen=True, slots=True)
class BroadcastLayout:
    name: str
    clock: NormalizedRegion
    radiant_kills: NormalizedRegion
    dire_kills: NormalizedRegion
    radiant_advantage: NormalizedRegion
    dire_advantage: NormalizedRegion
    broadcast_status: NormalizedRegion


STANDARD_DOTA_HUD = BroadcastLayout(
    "standard_dota_hud_1080p",
    NormalizedRegion(0.470, 0.015, 0.530, 0.047),
    NormalizedRegion(0.446, 0.008, 0.468, 0.052),
    NormalizedRegion(0.532, 0.008, 0.554, 0.052),
    NormalizedRegion(0.452, 0.038, 0.478, 0.055),
    NormalizedRegion(0.527, 0.038, 0.555, 0.055),
    NormalizedRegion(0.830, 0.000, 0.990, 0.280),
)

EPL_MASTERS_LIVE = replace(
    STANDARD_DOTA_HUD,
    name="epl_masters_live_1080p",
    radiant_kills=NormalizedRegion(0.446, 0.005, 0.468, 0.034),
    dire_kills=NormalizedRegion(0.532, 0.005, 0.554, 0.034),
)

WXC_GOTF_2026_LIVE = replace(
    STANDARD_DOTA_HUD,
    name="wxc_gotf_2026_live_1080p",
)

_LAYOUTS = {
    layout.name: layout
    for layout in (STANDARD_DOTA_HUD, EPL_MASTERS_LIVE, WXC_GOTF_2026_LIVE)
}


def layout_by_name(name: str) -> BroadcastLayout:
    try:
        return _LAYOUTS[name]
    except KeyError as error:
        raise ValueError("vision.layout_unsupported") from error
