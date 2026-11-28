from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from src.capture.normalizer import normalize_frame
from src.vision.detector import DetectionBox, EliminationDetector, TemplateSpec, non_max_suppression
from src.vision.template_extractor import extract_white_icon_template

REF_IMAGE_PATH = Path(__file__).resolve().parent / "fixtures" / "eliminated_ref.jpg"
DEFAULT_TEMPLATE_PATH = (
    Path(__file__).resolve().parent.parent / "assets" / "templates" / "eliminated_white_default.png"
)


def _load_default_spec() -> TemplateSpec:
    img = cv2.imread(str(DEFAULT_TEMPLATE_PATH), cv2.IMREAD_UNCHANGED)
    assert img is not None, f"Missing default template at {DEFAULT_TEMPLATE_PATH}"
    return TemplateSpec(
        name="default_white",
        image=img,
        white_filter=True,
        multi_scale=True,
    )


def test_extract_white_icon_template_produces_bgra_with_valid_mask():
    ref = cv2.imread(str(REF_IMAGE_PATH))
    assert ref is not None
    # Top-left white icon region around (x=73..135, y=105..167)
    patch = ref[102:171, 70:139]
    tmpl = extract_white_icon_template(patch)
    assert tmpl is not None
    assert tmpl.ndim == 3 and tmpl.shape[2] == 4
    alpha = tmpl[:, :, 3]
    # Must contain both masked-in icon pixels and masked-out margin/corners
    assert np.count_nonzero(alpha > 127) > 100
    assert np.count_nonzero(alpha == 0) > 10


def test_detect_reference_image_exact_4_white_0_red():
    ref = cv2.imread(str(REF_IMAGE_PATH))
    assert ref is not None
    detector = EliminationDetector([_load_default_spec()])
    result = detector.detect(ref, threshold=0.72)

    assert result.count == 4, f"Expected 4 white icons, got {result.count}: {result.boxes}"
    for box in result.boxes:
        cx = box.x + box.w / 2.0
        assert cx < 200, f"Unexpected detection outside left column: {box}"


def test_detect_reference_image_at_720p_scales():
    ref = cv2.imread(str(REF_IMAGE_PATH))
    assert ref is not None
    detector = EliminationDetector([_load_default_spec()])

    for scale in (0.55, 0.70):
        resized = cv2.resize(
            ref,
            (int(round(ref.shape[1] * scale)), int(round(ref.shape[0] * scale))),
            interpolation=cv2.INTER_AREA,
        )
        result = detector.detect(resized, threshold=0.70)
        assert result.count == 4, f"Scale {scale} expected 4, got {result.count}: {result.boxes}"
        for box in result.boxes:
            cx = box.x + box.w / 2.0
            assert cx < resized.shape[1] * 0.5


def test_reject_red_icons_only_crop():
    ref = cv2.imread(str(REF_IMAGE_PATH))
    assert ref is not None
    right_only = ref[:, 200:]
    detector = EliminationDetector([_load_default_spec()])
    result = detector.detect(right_only, threshold=0.60)
    assert result.count == 0, f"Red icons should be rejected, got {result.boxes}"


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


def test_custom_non_white_template_without_white_filter():
    scene = np.full((240, 320, 3), 30, dtype=np.uint8)
    tmpl = np.zeros((32, 32, 3), dtype=np.uint8)
    tmpl[:, :] = (40, 120, 220)
    cv2.circle(tmpl, (16, 16), 9, (20, 200, 240), -1)
    scene[40:72, 60:92] = tmpl
    scene[140:172, 180:212] = tmpl

    detector = EliminationDetector(
        [TemplateSpec(name="custom_color", image=tmpl, white_filter=False, multi_scale=False)]
    )
    result = detector.detect(scene, threshold=0.85)
    assert result.count == 2


def test_roi_smaller_than_template_safe():
    tiny_roi = np.zeros((16, 16, 3), dtype=np.uint8)
    detector = EliminationDetector([_load_default_spec()])
    result = detector.detect(tiny_roi, threshold=0.72)
    assert result.count == 0
    assert result.max_score == 0.0


def test_detect_normalized_reference_image_exact_4_white_0_red():
    ref = cv2.imread(str(REF_IMAGE_PATH))
    assert ref is not None
    norm = normalize_frame(ref, target_short_side=720)
    assert norm is not None
    detector = EliminationDetector([_load_default_spec()])
    result = detector.detect(norm, threshold=0.72)

    assert result.count == 4, f"Expected 4 white icons on 720p-normalized ref, got {result.count}: {result.boxes}"
    for box in result.boxes:
        cx = box.x + box.w / 2.0
        assert cx < norm.shape[1] * 0.5, f"Unexpected detection outside left column: {box}"
