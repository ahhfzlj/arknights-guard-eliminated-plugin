from __future__ import annotations

import cv2
import numpy as np


def extract_white_icon_template(
    patch_bgr: np.ndarray | None,
    min_brightness: int = 160,
    max_chroma_diff: int = 45,
) -> np.ndarray | None:
    """Extract a 4-channel BGRA masked template around a white elimination icon.

    The alpha mask covers the convex hull of the white strokes so that both
    the bright strokes and the semi-transparent dark interior contribute
    contrast to ``cv2.TM_CCOEFF_NORMED``, while outer corners and avatar
    margins are masked out (alpha = 0).
    """
    if patch_bgr is None or not isinstance(patch_bgr, np.ndarray) or patch_bgr.ndim != 3:
        return None
    if patch_bgr.shape[0] < 12 or patch_bgr.shape[1] < 12 or patch_bgr.shape[2] < 3:
        return None

    bgr = patch_bgr[:, :, :3]
    b, g, r = cv2.split(bgr)
    mx = np.maximum(np.maximum(b, g), r)
    mn = np.minimum(np.minimum(b, g), r)
    white_mask = (
        (b >= min_brightness)
        & (g >= min_brightness)
        & (r >= min_brightness)
        & ((mx - mn) <= max_chroma_diff)
    ).astype(np.uint8) * 255

    # Remove tiny isolated specks
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(white_mask)
    cleaned = np.zeros_like(white_mask)
    for idx in range(1, num_labels):
        if stats[idx, cv2.CC_STAT_AREA] >= 12:
            cleaned[labels == idx] = 255

    ys, xs = np.where(cleaned > 0)
    if len(xs) < 25:
        return None

    x1 = max(0, int(xs.min()) - 1)
    y1 = max(0, int(ys.min()) - 1)
    x2 = min(bgr.shape[1], int(xs.max()) + 2)
    y2 = min(bgr.shape[0], int(ys.max()) + 2)
    if x2 - x1 < 10 or y2 - y1 < 10:
        return None

    sub_bgr = bgr[y1:y2, x1:x2]
    sub_white = cleaned[y1:y2, x1:x2]
    pts = np.column_stack(np.where(sub_white > 0))[:, ::-1]  # (x, y)
    hull = cv2.convexHull(pts)

    alpha = np.zeros((sub_bgr.shape[0], sub_bgr.shape[1]), dtype=np.uint8)
    cv2.fillConvexPoly(alpha, hull, 255)

    # Erode slightly only if large enough? No, keep exact convex hull covering white border;
    # pixels outside the chamfered corner and outside border remain alpha=0.
    bgra = cv2.cvtColor(sub_bgr, cv2.COLOR_BGR2BGRA)
    bgra[:, :, 3] = alpha
    return bgra
