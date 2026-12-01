from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import cv2
import numpy as np

from src.vision.template_extractor import compute_red_excess


@dataclass
class TemplateSpec:
    name: str
    image: np.ndarray  # BGR or BGRA uint8
    color_filter: str = "red"  # "red" | "white" | "none"
    white_filter: bool | None = None  # deprecated alias for backward compatibility
    multi_scale: bool = True
    scales: tuple[float, ...] = (0.58, 0.68, 0.78, 0.88, 1.00, 1.12, 1.28, 1.48, 1.72, 2.00)

    def __post_init__(self) -> None:
        if self.white_filter is True:
            self.color_filter = "white"
        elif self.white_filter is False and self.color_filter == "red":
            self.color_filter = "none"
        if self.color_filter not in ("red", "white", "none"):
            self.color_filter = "none"

    @classmethod
    def from_file(
        cls,
        name: str,
        path: str | Path,
        color_filter: str = "red",
        white_filter: bool | None = None,
        multi_scale: bool = True,
    ) -> "TemplateSpec | None":
        p = Path(path)
        if not p.exists():
            return None
        # Support Unicode paths on Windows via np.fromfile + cv2.imdecode
        data = np.fromfile(str(p), dtype=np.uint8)
        img = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
        if img is None:
            return None
        return cls(
            name=name,
            image=img,
            color_filter=color_filter,
            white_filter=white_filter,
            multi_scale=multi_scale,
        )


@dataclass
class DetectionBox:
    x: int
    y: int
    w: int
    h: int
    score: float
    template_name: str


@dataclass
class DetectionResult:
    boxes: list[DetectionBox] = field(default_factory=list)
    max_score: float = 0.0

    @property
    def count(self) -> int:
        return len(self.boxes)


def _compute_iou(a: DetectionBox, b: DetectionBox) -> float:
    ax1, ay1, ax2, ay2 = a.x, a.y, a.x + a.w, a.y + a.h
    bx1, by1, bx2, by2 = b.x, b.y, b.x + b.w, b.y + b.h

    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)
    iw = max(0, ix2 - ix1)
    ih = max(0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    union = a.w * a.h + b.w * b.h - inter
    if union <= 0:
        return 0.0
    return inter / float(union)


def non_max_suppression(
    boxes: Iterable[DetectionBox],
    iou_threshold: float = 0.35,
) -> list[DetectionBox]:
    """Suppress overlapping detection boxes, keeping highest-scoring boxes."""
    ordered = sorted(boxes, key=lambda b: b.score, reverse=True)
    kept: list[DetectionBox] = []
    for candidate in ordered:
        if all(_compute_iou(candidate, k) < iou_threshold for k in kept):
            kept.append(candidate)
    return kept


def _is_white_stroke_match(
    patch_bgr: np.ndarray,
    stroke_mask: np.ndarray,
) -> bool:
    """Verify that the matched stroke pixels in patch_bgr are bright neutral white."""
    if patch_bgr.shape[:2] != stroke_mask.shape[:2]:
        return False
    ys, xs = np.where(stroke_mask)
    if len(xs) < 8:
        return True
    pixels = patch_bgr[ys, xs]
    mean_b = float(pixels[:, 0].mean())
    mean_g = float(pixels[:, 1].mean())
    mean_r = float(pixels[:, 2].mean())

    if mean_b < 135.0 or mean_g < 135.0 or mean_r < 140.0:
        return False
    if (mean_r - mean_b) > 45.0:
        return False
    if (max(mean_b, mean_g, mean_r) - min(mean_b, mean_g, mean_r)) > 45.0:
        return False
    return True


def _is_red_stroke_match(
    patch_bgr: np.ndarray,
    stroke_mask: np.ndarray,
) -> bool:
    """Verify that the matched stroke pixels in patch_bgr are strongly red-dominant."""
    if patch_bgr.shape[:2] != stroke_mask.shape[:2]:
        return False
    ys, xs = np.where(stroke_mask)
    if len(xs) < 8:
        return True
    pixels = patch_bgr[ys, xs]
    mean_b = float(pixels[:, 0].mean())
    mean_g = float(pixels[:, 1].mean())
    mean_r = float(pixels[:, 2].mean())

    if mean_r < 75.0:
        return False
    if (mean_r - mean_g) < 22.0:
        return False
    if (mean_r - 0.65 * mean_g - 0.35 * mean_b) < 18.0:
        return False
    return True


class EliminationDetector:
    """Multi-template, multi-scale template matching with color purity filter and NMS."""

    def __init__(
        self,
        templates: list[TemplateSpec] | None = None,
        iou_threshold: float = 0.35,
    ) -> None:
        self.templates: list[TemplateSpec] = list(templates or [])
        self.iou_threshold = iou_threshold

    def set_templates(self, templates: list[TemplateSpec]) -> None:
        self.templates = list(templates)

    def detect(self, roi_bgr: np.ndarray | None, threshold: float = 0.75) -> DetectionResult:
        if roi_bgr is None or not isinstance(roi_bgr, np.ndarray) or roi_bgr.ndim != 3:
            return DetectionResult()
        rh, rw = roi_bgr.shape[:2]
        if rh <= 0 or rw <= 0 or not self.templates:
            return DetectionResult()

        bgr = roi_bgr[:, :, :3]
        roi_gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        roi_red = compute_red_excess(bgr) if any(s.color_filter == "red" for s in self.templates) else None
        candidates: list[DetectionBox] = []
        global_max_score = 0.0

        for spec in self.templates:
            img = spec.image
            if img is None or img.ndim < 2 or img.shape[0] < 4 or img.shape[1] < 4:
                continue

            if img.ndim == 3 and img.shape[2] == 4:
                tmpl_bgr = img[:, :, :3]
                tmpl_mask = (img[:, :, 3] > 127).astype(np.uint8) * 255
                tmpl_gray = cv2.cvtColor(tmpl_bgr, cv2.COLOR_BGR2GRAY)
            elif img.ndim == 3:
                tmpl_bgr = img[:, :, :3]
                tmpl_mask = None
                tmpl_gray = cv2.cvtColor(tmpl_bgr, cv2.COLOR_BGR2GRAY)
            else:
                tmpl_bgr = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
                tmpl_mask = None
                tmpl_gray = img

            cf = spec.color_filter
            tmpl_red = compute_red_excess(tmpl_bgr) if cf == "red" else None

            if cf == "red" and tmpl_red is not None:
                cutoff = max(28.0, float(np.percentile(tmpl_red, 65)))
                base_stroke = tmpl_red >= cutoff
            elif cf == "white":
                if tmpl_mask is not None and np.any(tmpl_mask > 0):
                    valid_vals = tmpl_gray[tmpl_mask > 0]
                    cutoff = max(140.0, float(np.percentile(valid_vals, 65)))
                    base_stroke = (tmpl_mask > 0) & (tmpl_gray >= cutoff)
                else:
                    cutoff = max(140.0, float(np.percentile(tmpl_gray, 65)))
                    base_stroke = tmpl_gray >= cutoff
            else:
                base_stroke = None

            scales = spec.scales if spec.multi_scale else (1.0,)
            base_h, base_w = tmpl_gray.shape[:2]

            for scale in scales:
                sw = max(4, int(round(base_w * scale)))
                sh = max(4, int(round(base_h * scale)))
                if sw > rw or sh > rh:
                    continue

                if sw == base_w and sh == base_h:
                    s_gray = tmpl_gray
                    s_bgr = tmpl_bgr
                    s_red = tmpl_red
                    s_mask = tmpl_mask
                    s_stroke = base_stroke
                else:
                    interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR
                    s_gray = cv2.resize(tmpl_gray, (sw, sh), interpolation=interp)
                    s_bgr = cv2.resize(tmpl_bgr, (sw, sh), interpolation=interp)
                    s_red = cv2.resize(tmpl_red, (sw, sh), interpolation=interp) if tmpl_red is not None else None
                    s_mask = (
                        cv2.resize(tmpl_mask, (sw, sh), interpolation=cv2.INTER_NEAREST)
                        if tmpl_mask is not None
                        else None
                    )
                    s_stroke = (
                        cv2.resize(base_stroke.astype(np.uint8), (sw, sh), interpolation=cv2.INTER_NEAREST) > 0
                        if base_stroke is not None
                        else None
                    )

                if s_mask is not None and np.count_nonzero(s_mask) < 16:
                    continue

                try:
                    if cf == "red" and roi_red is not None and s_red is not None:
                        res = cv2.matchTemplate(roi_red, s_red, cv2.TM_CCOEFF_NORMED, mask=s_mask)
                    elif cf == "white":
                        res = cv2.matchTemplate(roi_gray, s_gray, cv2.TM_CCOEFF_NORMED, mask=s_mask)
                    else:
                        res = cv2.matchTemplate(bgr, s_bgr, cv2.TM_CCOEFF_NORMED, mask=s_mask)
                except cv2.error:
                    continue

                res = np.nan_to_num(res, nan=0.0, posinf=0.0, neginf=0.0)
                if res.size == 0:
                    continue

                local_max = float(res.max())
                if local_max < threshold:
                    if cf == "none":
                        global_max_score = max(global_max_score, min(1.0, local_max))
                    continue

                dilated = cv2.dilate(res, np.ones((3, 3), dtype=np.uint8))
                ys, xs = np.where((res >= threshold) & (res >= dilated - 1e-6))

                scores = res[ys, xs]
                order = np.argsort(scores)[::-1][:100]
                for idx in order:
                    y = int(ys[idx])
                    x = int(xs[idx])
                    score = float(min(1.0, scores[idx]))
                    if cf == "red" and roi_red is not None:
                        patch_red = roi_red[y : y + sh, x : x + sw]
                        if float(patch_red.std()) < 6.0:
                            continue
                    else:
                        patch_gray = roi_gray[y : y + sh, x : x + sw]
                        if float(patch_gray.std()) < 10.0:
                            continue

                    if cf == "red" and s_stroke is not None:
                        patch_bgr = bgr[y : y + sh, x : x + sw]
                        if not _is_red_stroke_match(patch_bgr, s_stroke):
                            continue
                    elif cf == "white" and s_stroke is not None:
                        patch_bgr = bgr[y : y + sh, x : x + sw]
                        if not _is_white_stroke_match(patch_bgr, s_stroke):
                            continue

                    global_max_score = max(global_max_score, score)
                    candidates.append(
                        DetectionBox(
                            x=x,
                            y=y,
                            w=sw,
                            h=sh,
                            score=score,
                            template_name=spec.name,
                        )
                    )

        kept = non_max_suppression(candidates, iou_threshold=self.iou_threshold)
        if kept:
            global_max_score = max(global_max_score, max(b.score for b in kept))
        return DetectionResult(boxes=kept, max_score=global_max_score)
