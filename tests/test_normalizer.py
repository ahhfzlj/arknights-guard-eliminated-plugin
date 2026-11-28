from __future__ import annotations

import numpy as np

from src.capture.normalizer import crop_roi, normalize_frame


def test_normalize_frame_standard_resolutions():
    for h, w, expected_w in [
        (1080, 1920, 1280),
        (1440, 2560, 1280),
        (2160, 3840, 1280),
        (1080, 2560, 1707),  # 21:9 ultrawide preserves aspect ratio
        (1280, 720, 720),    # portrait short side=720 stays 720x1280
    ]:
        frame = np.zeros((h, w, 3), dtype=np.uint8)
        out = normalize_frame(frame, target_short_side=720)
        assert out is not None
        assert min(out.shape[0], out.shape[1]) == 720
        assert out.shape[1] == expected_w


def test_normalize_frame_invalid_inputs():
    assert normalize_frame(None) is None
    assert normalize_frame(np.zeros((0, 0, 3), dtype=np.uint8)) is None
    assert normalize_frame(np.zeros((0, 100, 3), dtype=np.uint8)) is None


def test_crop_roi_normal_and_clamped():
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    frame[100:200, 50:150] = 255

    crop, box = crop_roi(frame, [0.0, 0.0, 0.25, 0.5])
    assert crop is not None
    assert box == (0, 0, 320, 360)
    assert crop.shape == (360, 320, 3)

    # Out-of-bounds roi_rel gets safely clamped
    crop2, box2 = crop_roi(frame, [-0.5, 0.5, 2.0, 1.0])
    assert crop2 is not None
    assert box2 == (0, 360, 1280, 720)


def test_crop_roi_invalid_returns_none():
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    crop, box = crop_roi(frame, [0.5, 0.5, 0.0, 0.2])
    assert crop is None
    assert box == (0, 0, 0, 0)

    crop_none, box_none = crop_roi(None, [0.0, 0.0, 0.5, 0.5])
    assert crop_none is None
    assert box_none == (0, 0, 0, 0)
