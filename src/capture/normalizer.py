from __future__ import annotations

import cv2
import numpy as np


def normalize_frame(
    frame: np.ndarray | None,
    target_short_side: int = 720,
) -> np.ndarray | None:
    """Scale a frame proportionally so its shorter side equals target_short_side."""
    if frame is None or not isinstance(frame, np.ndarray) or frame.ndim < 2:
        return None
    h, w = frame.shape[:2]
    if h <= 0 or w <= 0 or target_short_side <= 0:
        return None

    short_side = min(h, w)
    if short_side == target_short_side:
        return frame

    scale = target_short_side / float(short_side)
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    if new_w < w:
        interp = cv2.INTER_AREA
    else:
        interp = cv2.INTER_LINEAR
    return cv2.resize(frame, (new_w, new_h), interpolation=interp)


def crop_roi(
    frame: np.ndarray | None,
    roi_rel: list[float] | tuple[float, float, float, float],
) -> tuple[np.ndarray | None, tuple[int, int, int, int]]:
    """Crop frame using relative [x, y, w, h] coordinates, clamping safely to bounds."""
    if frame is None or not isinstance(frame, np.ndarray) or frame.ndim < 2:
        return None, (0, 0, 0, 0)
    h, w = frame.shape[:2]
    if h <= 0 or w <= 0 or len(roi_rel) != 4:
        return None, (0, 0, 0, 0)

    rx, ry, rw, rh = [float(v) for v in roi_rel]
    if rw <= 0 or rh <= 0:
        return None, (0, 0, 0, 0)

    x1 = max(0, min(w - 1, int(round(rx * w))))
    y1 = max(0, min(h - 1, int(round(ry * h))))
    x2 = max(x1, min(w, int(round((rx + rw) * w))))
    y2 = max(y1, min(h, int(round((ry + rh) * h))))

    if x2 <= x1 or y2 <= y1:
        return None, (0, 0, 0, 0)

    return frame[y1:y2, x1:x2], (x1, y1, x2, y2)
