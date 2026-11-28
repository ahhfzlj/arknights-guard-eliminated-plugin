from __future__ import annotations

import threading
import time
from dataclasses import dataclass

import cv2
import numpy as np
from PySide6.QtCore import QThread, Signal

from src.capture.normalizer import crop_roi, normalize_frame
from src.config.manager import TriggerConfig
from src.vision.detector import DetectionBox, EliminationDetector, TemplateSpec
from src.vision.state_machine import EliminationStateMachine


@dataclass
class FrameSnapshot:
    normalized_frame: np.ndarray
    roi_frame: np.ndarray | None
    annotated_roi: np.ndarray | None
    roi_box: tuple[int, int, int, int]
    raw_count: int
    confirmed_count: int
    session_max_count: int
    max_score: float
    status_text: str
    locked: bool


def draw_detections_on_roi(
    roi_bgr: np.ndarray | None,
    boxes: list[DetectionBox],
) -> np.ndarray | None:
    if roi_bgr is None:
        return None
    vis = roi_bgr.copy()
    for box in boxes:
        cv2.rectangle(vis, (box.x, box.y), (box.x + box.w, box.y + box.h), (0, 230, 118), 2)
        label = f"{box.score:.2f}"
        ty = max(14, box.y - 4)
        cv2.putText(
            vis,
            label,
            (box.x, ty),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (0, 230, 118),
            1,
            cv2.LINE_AA,
        )
    return vis


class CaptureWorker(QThread):
    """Background capture + OpenCV matching thread (2-4 FPS rate-limited)."""

    frame_processed = Signal(object)  # FrameSnapshot
    triggered = Signal(int)           # confirmed_count
    auto_reset_happened = Signal()
    capture_error = Signal(str)

    def __init__(
        self,
        session,
        detector: EliminationDetector,
        roi_rel: list[float],
        threshold: float,
        trigger_cfg: TriggerConfig,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._session = session
        self._detector = detector
        self._param_lock = threading.Lock()
        self._roi_rel = list(roi_rel)
        self._threshold = float(threshold)
        self._fps = max(1, min(10, int(trigger_cfg.fps)))
        self._state_machine = EliminationStateMachine(
            mode=trigger_cfg.mode,
            debounce_frames=trigger_cfg.debounce_frames,
            auto_reset_sec=trigger_cfg.auto_reset_sec,
        )
        self._stop_event = threading.Event()

    def update_runtime_params(
        self,
        roi_rel: list[float] | None = None,
        threshold: float | None = None,
        trigger_cfg: TriggerConfig | None = None,
        templates: list[TemplateSpec] | None = None,
    ) -> None:
        with self._param_lock:
            if roi_rel is not None and len(roi_rel) == 4:
                self._roi_rel = [float(v) for v in roi_rel]
            if threshold is not None:
                self._threshold = float(threshold)
            if trigger_cfg is not None:
                self._fps = max(1, min(10, int(trigger_cfg.fps)))
                self._state_machine.configure(
                    mode=trigger_cfg.mode,
                    debounce_frames=trigger_cfg.debounce_frames,
                    auto_reset_sec=trigger_cfg.auto_reset_sec,
                )
            if templates is not None:
                self._detector.set_templates(templates)

    def reset_state(self) -> None:
        with self._param_lock:
            self._state_machine.reset()

    def stop_worker(self) -> None:
        self._stop_event.set()

    def step_once(self, now: float | None = None) -> FrameSnapshot | None:
        raw = self._session.grab_frame()
        if raw is None:
            self.capture_error.emit("截图失败：目标窗口或设备暂不可用")
            return None

        norm = normalize_frame(raw, target_short_side=720)
        if norm is None:
            return None

        with self._param_lock:
            roi_rel = list(self._roi_rel)
            threshold = self._threshold

        roi_bgr, roi_box = crop_roi(norm, roi_rel)
        if roi_bgr is None:
            det_boxes: list[DetectionBox] = []
            max_score = 0.0
            annotated = None
        else:
            with self._param_lock:
                det = self._detector.detect(roi_bgr, threshold=threshold)
            det_boxes = det.boxes
            max_score = det.max_score
            annotated = draw_detections_on_roi(roi_bgr, det_boxes)

        with self._param_lock:
            ev = self._state_machine.update(len(det_boxes), now=now)

        if ev.auto_reset_triggered:
            status_text = "已自动重置 (5秒归零)"
        elif ev.locked:
            status_text = "单局已触发并锁定"
        elif ev.should_play:
            status_text = f"触发播放! 确认淘汰 {ev.confirmed_count} 人"
        elif ev.raw_count > 0:
            status_text = f"监测中 (已确认 {ev.confirmed_count} / 历史最高 {ev.session_max_count})"
        else:
            status_text = "监测中 (等待淘汰)"

        snap = FrameSnapshot(
            normalized_frame=norm,
            roi_frame=roi_bgr,
            annotated_roi=annotated,
            roi_box=roi_box,
            raw_count=ev.raw_count,
            confirmed_count=ev.confirmed_count,
            session_max_count=ev.session_max_count,
            max_score=max_score,
            status_text=status_text,
            locked=ev.locked,
        )
        self.frame_processed.emit(snap)
        if ev.auto_reset_triggered:
            self.auto_reset_happened.emit()
        if ev.should_play:
            self.triggered.emit(ev.confirmed_count)
        return snap

    def run(self) -> None:
        try:
            while not self._stop_event.is_set():
                t0 = time.monotonic()
                self.step_once()
                with self._param_lock:
                    interval = 1.0 / max(1, self._fps)
                elapsed = time.monotonic() - t0
                remain = max(0.02, interval - elapsed)
                self._stop_event.wait(remain)
        finally:
            self._session.close()
