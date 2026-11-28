from __future__ import annotations

import cv2
import numpy as np
from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


def bgr_to_pixmap(frame_bgr: np.ndarray) -> QPixmap:
    rgb = cv2.cvtColor(frame_bgr[:, :, :3], cv2.COLOR_BGR2RGB)
    h, w, ch = rgb.shape
    bytes_per_line = ch * w
    qimg = QImage(rgb.data, w, h, bytes_per_line, QImage.Format.Format_RGB888).copy()
    return QPixmap.fromImage(qimg)


class _CropCanvas(QWidget):
    selection_changed = Signal(QRect)

    def __init__(self, pixmap: QPixmap, initial_rect: QRect | None = None, parent=None) -> None:
        super().__init__(parent)
        self._pixmap = pixmap
        self._dragging = False
        self._start = QPoint()
        self._end = QPoint()
        self._rect = initial_rect if initial_rect is not None else QRect()

        # Fit large 720p+ previews comfortably on screen while keeping aspect ratio
        max_w, max_h = 1080, 620
        pw, ph = pixmap.width(), pixmap.height()
        scale = min(1.0, max_w / max(1, pw), max_h / max(1, ph))
        self._scale = scale
        self.setFixedSize(max(100, int(round(pw * scale))), max(100, int(round(ph * scale))))
        self.setCursor(Qt.CursorShape.CrossCursor)

    @property
    def selected_image_rect(self) -> QRect:
        if self._rect.isNull() or self._rect.width() < 4 or self._rect.height() < 4:
            return QRect()
        inv = 1.0 / max(1e-6, self._scale)
        x = max(0, min(self._pixmap.width() - 1, int(round(self._rect.x() * inv))))
        y = max(0, min(self._pixmap.height() - 1, int(round(self._rect.y() * inv))))
        w = max(1, min(self._pixmap.width() - x, int(round(self._rect.width() * inv))))
        h = max(1, min(self._pixmap.height() - y, int(round(self._rect.height() * inv))))
        return QRect(x, y, w, h)

    def set_initial_image_rect(self, img_rect: QRect) -> None:
        self._rect = QRect(
            int(round(img_rect.x() * self._scale)),
            int(round(img_rect.y() * self._scale)),
            int(round(img_rect.width() * self._scale)),
            int(round(img_rect.height() * self._scale)),
        )
        self.update()
        self.selection_changed.emit(self.selected_image_rect)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            pos = event.position().toPoint()
            pos.setX(max(0, min(self.width(), pos.x())))
            pos.setY(max(0, min(self.height(), pos.y())))
            self._start = pos
            self._end = pos
            self._rect = QRect(self._start, self._end).normalized()
            self.update()

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._dragging:
            pos = event.position().toPoint()
            pos.setX(max(0, min(self.width(), pos.x())))
            pos.setY(max(0, min(self.height(), pos.y())))
            self._end = pos
            self._rect = QRect(self._start, self._end).normalized()
            self.update()
            self.selection_changed.emit(self.selected_image_rect)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            pos = event.position().toPoint()
            pos.setX(max(0, min(self.width(), pos.x())))
            pos.setY(max(0, min(self.height(), pos.y())))
            self._end = pos
            self._rect = QRect(self._start, self._end).normalized()
            self.update()
            self.selection_changed.emit(self.selected_image_rect)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.drawPixmap(self.rect(), self._pixmap)
        if not self._rect.isNull() and self._rect.width() > 1 and self._rect.height() > 1:
            painter.fillRect(self._rect, QColor(0, 230, 118, 40))
            pen = QPen(QColor(0, 230, 118), 2)
            painter.setPen(pen)
            painter.drawRect(self._rect)


class RoiSelectorDialog(QDialog):
    """Interactive selector on the 720p normalized frame for ROI or custom template capture."""

    def __init__(
        self,
        frame_bgr: np.ndarray,
        mode: str = "roi",
        initial_roi_rel: list[float] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._frame = frame_bgr
        self._mode = mode
        self.selected_roi_rel: list[float] | None = None
        self.selected_patch_bgr: np.ndarray | None = None
        self.extract_white_mask: bool = True
        self.template_name: str = ""

        self.setWindowTitle("框选队友状态栏区域 (ROI)" if mode == "roi" else "截取自定义淘汰模板")
        self.setModal(True)

        layout = QVBoxLayout(self)
        tip = (
            "在 720p 归一化画面上拖拽框选整个左侧队友头像状态栏区域："
            if mode == "roi"
            else "请紧贴某个白色或自定义淘汰图标外框拖拽框选："
        )
        layout.addWidget(QLabel(tip))

        pix = bgr_to_pixmap(frame_bgr)
        self._canvas = _CropCanvas(pix, parent=self)
        layout.addWidget(self._canvas, alignment=Qt.AlignmentFlag.AlignCenter)

        self._coord_label = QLabel("未框选")
        layout.addWidget(self._coord_label)

        self._name_edit: QLineEdit | None = None
        self._white_mask_chk: QCheckBox | None = None
        if mode == "template":
            row = QHBoxLayout()
            row.addWidget(QLabel("模板名称:"))
            self._name_edit = QLineEdit("自定义淘汰模板")
            row.addWidget(self._name_edit)
            self._white_mask_chk = QCheckBox("提取白色透明掩码（推荐用于白色 ××o 图标）")
            self._white_mask_chk.setChecked(True)
            row.addWidget(self._white_mask_chk)
            layout.addLayout(row)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        cancel_btn = QPushButton("取消")
        ok_btn = QPushButton("确定保存")
        ok_btn.setObjectName("primaryBtn")
        cancel_btn.clicked.connect(self.reject)
        ok_btn.clicked.connect(self._on_accept)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(ok_btn)
        layout.addLayout(btn_row)

        self._canvas.selection_changed.connect(self._on_selection_changed)
        if mode == "roi" and initial_roi_rel and len(initial_roi_rel) == 4:
            h, w = frame_bgr.shape[:2]
            rx, ry, rw, rh = initial_roi_rel
            self._canvas.set_initial_image_rect(
                QRect(int(rx * w), int(ry * h), int(rw * w), int(rh * h))
            )

    def _on_selection_changed(self, rect: QRect) -> None:
        if rect.isNull():
            self._coord_label.setText("未框选")
            return
        h, w = self._frame.shape[:2]
        rx = rect.x() / max(1, w)
        ry = rect.y() / max(1, h)
        rw = rect.width() / max(1, w)
        rh = rect.height() / max(1, h)
        self._coord_label.setText(
            f"像素: ({rect.x()}, {rect.y()}, {rect.width()}×{rect.height()}) | 相对: [{rx:.3f}, {ry:.3f}, {rw:.3f}, {rh:.3f}]"
        )

    def _on_accept(self) -> None:
        rect = self._canvas.selected_image_rect
        if rect.isNull() or rect.width() < 10 or rect.height() < 10:
            QMessageBox.warning(self, "提示", "框选区域过小，请重新拖拽框选（至少 10×10 像素）。")
            return

        h, w = self._frame.shape[:2]
        self.selected_roi_rel = [
            round(rect.x() / max(1, w), 4),
            round(rect.y() / max(1, h), 4),
            round(rect.width() / max(1, w), 4),
            round(rect.height() / max(1, h), 4),
        ]
        self.selected_patch_bgr = self._frame[
            rect.y() : rect.y() + rect.height(),
            rect.x() : rect.x() + rect.width(),
        ].copy()

        if self._mode == "template":
            self.template_name = (self._name_edit.text().strip() if self._name_edit else "") or "自定义模板"
            self.extract_white_mask = self._white_mask_chk.isChecked() if self._white_mask_chk else True
        self.accept()
