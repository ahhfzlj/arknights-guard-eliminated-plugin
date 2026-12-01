from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from src.capture.normalizer import normalize_frame
from src.vision.detector import DetectionBox, EliminationDetector, TemplateSpec, non_max_suppression
from src.vision.template_extractor import extract_red_icon_template, extract_white_icon_template

FULL_GAME_REF_PATH = Path(__file__).resolve().parent / "fixtures" / "eliminated_full_game_ref.jpg"
OLD_REF_IMAGE_PATH = Path(__file__).resolve().parent / "fixtures" / "eliminated_ref.jpg"
DEFAULT_RED_TEMPLATE_PATH = (
    Path(__file__).resolve().parent.parent / "assets" / "templates" / "eliminated_red_default.png"
)


def _load_default_red_spec() -> TemplateSpec:
    img = cv2.imread(str(DEFAULT_RED_TEMPLATE_PATH), cv2.IMREAD_UNCHANGED)
    assert img is not None, f"Missing default red template at {DEFAULT_RED_TEMPLATE_PATH}"
    return TemplateSpec(
        name="default_red",
        image=img,
        color_filter="red",
        multi_scale=True,
    )


def test_extract_red_icon_template_produces_valid_bgr():
    full_img = cv2.imread(str(FULL_GAME_REF_PATH))
    assert full_img is not None
    norm = normalize_frame(full_img, target_short_side=720)
    assert norm is not None
    patch = norm[237:284, 120:167]
    tmpl = extract_red_icon_template(patch)
    assert tmpl is not None
    assert tmpl.ndim == 3 and tmpl.shape[2] >= 3
    assert tmpl.shape[0] >= 20 and tmpl.shape[1] >= 20


def test_extract_white_icon_template_produces_bgra_with_valid_mask():
    ref = cv2.imread(str(OLD_REF_IMAGE_PATH))
    assert ref is not None
    patch = ref[102:171, 70:139]
    tmpl = extract_white_icon_template(patch)
    assert tmpl is not None
    assert tmpl.ndim == 3 and tmpl.shape[2] == 4
    alpha = tmpl[:, :, 3]
    assert np.count_nonzero(alpha > 127) > 100
    assert np.count_nonzero(alpha == 0) > 10


def test_detect_full_game_screenshot_exact_3_red_0_white():
    full_img = cv2.imread(str(FULL_GAME_REF_PATH))
    assert full_img is not None
    detector = EliminationDetector([_load_default_red_spec()])

    for label, frame in [("raw", full_img), ("norm720", normalize_frame(full_img, 720))]:
        assert frame is not None
        result = detector.detect(frame, threshold=0.75)
        assert result.count == 3, f"{label}: Expected 3 red icons, got {result.count}: {result.boxes}"
        for box in result.boxes:
            cx_rel = (box.x + box.w / 2.0) / frame.shape[1]
            # Must hit the red icon column (x_rel ~ 0.09), NOT white avatar column (~0.04) or bottom-left chat icon
            assert 0.06 <= cx_rel <= 0.14, f"{label}: Unexpected detection x_rel={cx_rel:.3f}: {box}"


def test_reject_white_icons_only_crop():
    ref = cv2.imread(str(OLD_REF_IMAGE_PATH))
    assert ref is not None
    left_white_only = ref[:, :200]
    detector = EliminationDetector([_load_default_red_spec()])
    result = detector.detect(left_white_only, threshold=0.60)
    assert result.count == 0, f"White icons must be rejected, got {result.boxes}"


def test_detect_old_ref_red_icons_only():
    ref = cv2.imread(str(OLD_REF_IMAGE_PATH))
    assert ref is not None
    detector = EliminationDetector([_load_default_red_spec()])
    result = detector.detect(ref, threshold=0.72)
    assert result.count >= 3, f"Expected red icons detected on right column, got {result.boxes}"
    for box in result.boxes:
        cx = box.x + box.w / 2.0
        assert cx > 200, f"Detected left white icon unexpectedly: {box}"


def test_nms_merges_overlapping_detections():
    boxes = [
        DetectionBox(x=10, y=20, w=50, h=50, score=0.80, template_name="a"),
        DetectionBox(x=14, y=24, w=50, h=50, score=0.92, template_name="b"),
        DetectionBox(x=100, y=100, w=50, h=50, score=0.78, template_name="a"),
    ]
    kept = non_max_suppression(boxes, iou_threshold=0.35)
    assert len(kept) == 2
    assert kept[0].score == 0.92
    assert kept[1].x == 100


def test_custom_non_white_template_without_color_filter():
    scene = np.full((240, 320, 3), 30, dtype=np.uint8)
    tmpl = np.zeros((32, 32, 3), dtype=np.uint8)
    tmpl[:, :] = (40, 120, 220)
    cv2.circle(tmpl, (16, 16), 9, (20, 200, 240), -1)
    scene[40:72, 60:92] = tmpl
    scene[140:172, 180:212] = tmpl

    detector = EliminationDetector(
        [TemplateSpec(name="custom_color", image=tmpl, color_filter="none", multi_scale=False)]
    )
    result = detector.detect(scene, threshold=0.85)
    assert result.count == 2


def test_roi_smaller_than_template_safe():
    tiny_roi = np.zeros((16, 16, 3), dtype=np.uint8)
    detector = EliminationDetector([_load_default_red_spec()])
    result = detector.detect(tiny_roi, threshold=0.75)
    assert result.count == 0
    assert result.max_score == 0.0
