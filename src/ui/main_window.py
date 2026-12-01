from __future__ import annotations

import shutil
import time
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import Qt, QTimer, Slot
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from src.audio.player import AudioPlayer
from src.capture.backend import (
    WIN32_SCREENCAP_METHODS,
    AdbDeviceInfo,
    ReadOnlyCaptureSession,
    WindowInfo,
    list_adb_devices,
    list_win32_windows,
)
from src.capture.normalizer import normalize_frame
from src.capture.worker import CaptureWorker, FrameSnapshot, draw_detections_on_roi
from src.config.manager import (
    AppConfig,
    ConfigManager,
    ProfileConfig,
    TemplateEntry,
)
from src.paths import (
    BUILTIN_AUDIO_REL,
    get_builtin_test_image_path,
    get_user_templates_dir,
    resolve_resource_path,
)
from src.ui.roi_dialog import RoiSelectorDialog, bgr_to_pixmap
from src.vision.detector import EliminationDetector, TemplateSpec
from src.vision.simulator import EliminationSimulator
from src.vision.template_extractor import extract_red_icon_template

BUILTIN_AUDIO_DISPLAY = "[内置] 雨爱司凤版"


class MainWindow(QMainWindow):
    """Main dark-mode control panel and live debug preview window."""

    def __init__(
        self,
        config_manager: ConfigManager | None = None,
        audio_player: AudioPlayer | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("明日方舟「卫戍协议」队友淘汰娱乐插件（纯只读外置版）")
        self.resize(1140, 790)

        self._config_mgr = config_manager or ConfigManager()
        self._config: AppConfig = self._config_mgr.load()
        self._audio = audio_player or AudioPlayer()
        self._simulator = EliminationSimulator(self._config.trigger)
        self._zero_sim_timer = QTimer(self)
        self._zero_sim_timer.setInterval(500)
        self._zero_sim_timer.timeout.connect(self._on_zero_sim_tick)

        self._windows: list[WindowInfo] = []
        self._adb_devices: list[AdbDeviceInfo] = []
        self._worker: CaptureWorker | None = None
        self._last_normalized_frame: np.ndarray | None = None
        self._loading_ui = False

        self._build_ui()
        self._apply_config_to_ui()

    def _build_ui(self) -> None:
        root = QWidget(self)
        self.setCentralWidget(root)
        main_layout = QVBoxLayout(root)
        main_layout.setSpacing(10)
        main_layout.setContentsMargins(12, 12, 12, 12)

        # --- Top Bar: Profile + Connection + Start/Stop ---
        top_group = QGroupBox("连接与配置预设")
        top_layout = QVBoxLayout(top_group)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("配置预设:"))
        self.profile_combo = QComboBox()
        self.profile_combo.setMinimumWidth(140)
        row1.addWidget(self.profile_combo)

        self.new_profile_btn = QPushButton("新建")
        self.del_profile_btn = QPushButton("删除")
        self.save_cfg_btn = QPushButton("保存配置")
        row1.addWidget(self.new_profile_btn)
        row1.addWidget(self.del_profile_btn)
        row1.addWidget(self.save_cfg_btn)

        row1.addSpacing(16)
        row1.addWidget(QLabel("连接模式:"))
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Win32 窗口 (PC客户端 / 播放器)", "win32")
        self.mode_combo.addItem("ADB 模拟器后台 (MuMu / 雷电)", "adb")
        row1.addWidget(self.mode_combo)

        row1.addWidget(QLabel("Win32 截图:"))
        self.screencap_combo = QComboBox()
        for name in WIN32_SCREENCAP_METHODS:
            self.screencap_combo.addItem(name, name)
        row1.addWidget(self.screencap_combo)
        row1.addStretch()
        top_layout.addLayout(row1)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("目标窗口 / 设备:"))
        self.device_combo = QComboBox()
        self.device_combo.setMinimumWidth(420)
        row2.addWidget(self.device_combo, stretch=1)

        self.refresh_btn = QPushButton("刷新列表")
        self.preview_once_btn = QPushButton("抓取一帧预览")
        self.toggle_btn = QPushButton("开始监控")
        self.toggle_btn.setObjectName("primaryBtn")
        self.toggle_btn.setMinimumWidth(120)
        row2.addWidget(self.refresh_btn)
        row2.addWidget(self.preview_once_btn)
        row2.addWidget(self.toggle_btn)
        top_layout.addLayout(row2)

        main_layout.addWidget(top_group)

        # --- Middle Body: Left Preview + Right Controls ---
        body_layout = QHBoxLayout()
        body_layout.setSpacing(12)

        # Left: Debug Preview + Vision Params
        left_col = QVBoxLayout()
        preview_group = QGroupBox("实时调试预览 (短边 720p 归一化 ROI 区域)")
        pv_layout = QVBoxLayout(preview_group)

        self.preview_label = QLabel("尚未抓取画面\n请先选择目标窗口或模拟器，点击「抓取一帧预览」或「开始监控」")
        self.preview_label.setObjectName("previewBox")
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setMinimumSize(420, 340)
        pv_layout.addWidget(self.preview_label, stretch=1)

        roi_btn_row = QHBoxLayout()
        self.select_roi_btn = QPushButton("框选 ROI 区域")
        self.capture_tmpl_btn = QPushButton("从当前画面截取模板")
        self.roi_info_label = QLabel("ROI: [0.00, 0.12, 0.18, 0.72]")
        roi_btn_row.addWidget(self.select_roi_btn)
        roi_btn_row.addWidget(self.capture_tmpl_btn)
        roi_btn_row.addWidget(self.roi_info_label, stretch=1)
        pv_layout.addLayout(roi_btn_row)

        stats_row = QHBoxLayout()
        self.count_label = QLabel("当前淘汰数: 0")
        self.count_label.setObjectName("statValue")
        self.max_count_label = QLabel("本局最高: 0")
        self.score_label = QLabel("最高匹配度: 0.00")
        self.status_label = QLabel("当前状态: 待机")
        stats_row.addWidget(self.count_label)
        stats_row.addSpacing(12)
        stats_row.addWidget(self.max_count_label)
        stats_row.addSpacing(12)
        stats_row.addWidget(self.score_label)
        stats_row.addStretch()
        pv_layout.addLayout(stats_row)
        pv_layout.addWidget(self.status_label)

        thresh_row = QHBoxLayout()
        thresh_row.addWidget(QLabel("匹配阈值:"))
        self.threshold_slider = QSlider(Qt.Orientation.Horizontal)
        self.threshold_slider.setRange(40, 98)
        self.threshold_slider.setValue(75)
        self.threshold_val_label = QLabel("0.75")
        self.threshold_val_label.setMinimumWidth(40)
        thresh_row.addWidget(self.threshold_slider, stretch=1)
        thresh_row.addWidget(self.threshold_val_label)

        thresh_row.addSpacing(12)
        thresh_row.addWidget(QLabel("防抖帧数:"))
        self.debounce_spin = QSpinBox()
        self.debounce_spin.setRange(1, 15)
        self.debounce_spin.setValue(3)
        thresh_row.addWidget(self.debounce_spin)

        thresh_row.addWidget(QLabel("FPS:"))
        self.fps_spin = QSpinBox()
        self.fps_spin.setRange(2, 4)
        self.fps_spin.setValue(3)
        thresh_row.addWidget(self.fps_spin)
        pv_layout.addLayout(thresh_row)

        left_col.addWidget(preview_group, stretch=1)
        body_layout.addLayout(left_col, stretch=3)

        # Right: Trigger + Templates + Audio
        right_col = QVBoxLayout()

        # Trigger Group
        trig_group = QGroupBox("触发与防循环规则")
        trig_form = QFormLayout(trig_group)
        self.trigger_mode_combo = QComboBox()
        self.trigger_mode_combo.addItem("新增即触发（默认）", "incremental")
        self.trigger_mode_combo.addItem("单局仅播一次", "once_per_match")
        trig_form.addRow("触发模式:", self.trigger_mode_combo)

        reset_row = QHBoxLayout()
        self.auto_reset_spin = QDoubleSpinBox()
        self.auto_reset_spin.setRange(0.5, 60.0)
        self.auto_reset_spin.setSingleStep(0.5)
        self.auto_reset_spin.setSuffix(" 秒")
        self.manual_reset_btn = QPushButton("手动重置本局 (F9)")
        reset_row.addWidget(self.auto_reset_spin)
        reset_row.addWidget(self.manual_reset_btn)
        trig_form.addRow("归零自动重置:", reset_row)
        right_col.addWidget(trig_group)

        # Template Manager Group
        tmpl_group = QGroupBox("淘汰图标模板（默认识别红色 ××o 图标）")
        tmpl_layout = QVBoxLayout(tmpl_group)
        self.template_list = QListWidget()
        self.template_list.setMaximumHeight(130)
        tmpl_layout.addWidget(self.template_list)

        tmpl_btns = QHBoxLayout()
        self.import_tmpl_btn = QPushButton("导入图片")
        self.toggle_white_btn = QPushButton("切换颜色过滤")
        self.del_tmpl_btn = QPushButton("删除选中")
        tmpl_btns.addWidget(self.import_tmpl_btn)
        tmpl_btns.addWidget(self.toggle_white_btn)
        tmpl_btns.addWidget(self.del_tmpl_btn)
        tmpl_layout.addLayout(tmpl_btns)
        right_col.addWidget(tmpl_group)

        # Audio Group
        audio_group = QGroupBox("高潮音频播放设置 (pygame.mixer)")
        audio_form = QFormLayout(audio_group)

        file_row = QHBoxLayout()
        self.audio_path_edit = QLineEdit()
        self.audio_path_edit.setPlaceholderText("选择本地 .mp3 或 .wav 文件（默认内置雨爱司凤版）")
        self.browse_audio_btn = QPushButton("选择文件")
        self.restore_builtin_audio_btn = QPushButton("恢复内置雨爱")
        file_row.addWidget(self.audio_path_edit, stretch=1)
        file_row.addWidget(self.browse_audio_btn)
        file_row.addWidget(self.restore_builtin_audio_btn)
        audio_form.addRow("音频文件:", file_row)

        timing_row = QHBoxLayout()
        self.start_sec_spin = QDoubleSpinBox()
        self.start_sec_spin.setRange(0.0, 36000.0)
        self.start_sec_spin.setDecimals(1)
        self.start_sec_spin.setSuffix(" s")

        self.duration_sec_spin = QDoubleSpinBox()
        self.duration_sec_spin.setRange(0.0, 3600.0)
        self.duration_sec_spin.setSingleStep(1.0)
        self.duration_sec_spin.setDecimals(1)
        self.duration_sec_spin.setSuffix(" s")
        self.duration_sec_spin.setSpecialValueText("放完")
        self.duration_sec_spin.setToolTip("设为 0.0 时完整播放至音频自然结束")

        self.fadeout_sec_spin = QDoubleSpinBox()
        self.fadeout_sec_spin.setRange(0.0, 60.0)
        self.fadeout_sec_spin.setDecimals(1)
        self.fadeout_sec_spin.setSuffix(" s")

        timing_row.addWidget(QLabel("起始:"))
        timing_row.addWidget(self.start_sec_spin)
        timing_row.addWidget(QLabel("时长:"))
        timing_row.addWidget(self.duration_sec_spin)
        timing_row.addWidget(QLabel("淡出:"))
        timing_row.addWidget(self.fadeout_sec_spin)
        audio_form.addRow("高潮裁剪:", timing_row)

        self.retrigger_combo = QComboBox()
        self.retrigger_combo.addItem("打断重播", "interrupt")
        self.retrigger_combo.addItem("忽略（播完当前）", "ignore")
        audio_form.addRow("再次触发:", self.retrigger_combo)

        vol_row = QHBoxLayout()
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(80)
        self.volume_label = QLabel("80%")
        self.volume_label.setMinimumWidth(40)
        vol_row.addWidget(self.volume_slider, stretch=1)
        vol_row.addWidget(self.volume_label)
        audio_form.addRow("音量:", vol_row)

        audio_btns = QHBoxLayout()
        self.test_audio_btn = QPushButton("试听测试")
        self.stop_audio_btn = QPushButton("立即停止")
        audio_btns.addWidget(self.test_audio_btn)
        audio_btns.addWidget(self.stop_audio_btn)
        audio_form.addRow("", audio_btns)

        right_col.addWidget(audio_group)

        # Simulation & Offline Verification Group
        sim_group = QGroupBox("测试与模拟（无需进游戏）")
        sim_layout = QVBoxLayout(sim_group)

        sim_row1 = QHBoxLayout()
        self.sim_plus_one_btn = QPushButton("模拟淘汰 +1")
        self.sim_plus_two_btn = QPushButton("模拟多人淘汰 (+2)")
        self.sim_zero_reset_btn = QPushButton("模拟归零(测自动重置)")
        sim_row1.addWidget(self.sim_plus_one_btn)
        sim_row1.addWidget(self.sim_plus_two_btn)
        sim_row1.addWidget(self.sim_zero_reset_btn)
        sim_layout.addLayout(sim_row1)

        sim_row2 = QHBoxLayout()
        self.test_builtin_img_btn = QPushButton("用内置参考图测试")
        self.test_local_img_btn = QPushButton("载入图片测试识别")
        sim_row2.addWidget(self.test_builtin_img_btn)
        sim_row2.addWidget(self.test_local_img_btn)
        sim_layout.addLayout(sim_row2)

        right_col.addWidget(sim_group)
        right_col.addStretch()

        body_layout.addLayout(right_col, stretch=2)
        main_layout.addLayout(body_layout, stretch=1)

        # Wire signals
        self.profile_combo.currentTextChanged.connect(self._on_profile_changed)
        self.new_profile_btn.clicked.connect(self._on_new_profile)
        self.del_profile_btn.clicked.connect(self._on_delete_profile)
        self.save_cfg_btn.clicked.connect(self._on_save_clicked)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        self.screencap_combo.currentIndexChanged.connect(self._on_profile_field_edited)
        self.device_combo.currentIndexChanged.connect(self._on_device_changed)
        self.refresh_btn.clicked.connect(self.refresh_targets)
        self.preview_once_btn.clicked.connect(self._on_grab_single_preview)
        self.toggle_btn.clicked.connect(self._on_toggle_monitoring)

        self.select_roi_btn.clicked.connect(self._on_select_roi)
        self.capture_tmpl_btn.clicked.connect(self._on_capture_template)
        self.threshold_slider.valueChanged.connect(self._on_threshold_changed)
        self.debounce_spin.valueChanged.connect(self._on_trigger_cfg_changed)
        self.fps_spin.valueChanged.connect(self._on_trigger_cfg_changed)
        self.trigger_mode_combo.currentIndexChanged.connect(self._on_trigger_cfg_changed)
        self.auto_reset_spin.valueChanged.connect(self._on_trigger_cfg_changed)
        self.manual_reset_btn.clicked.connect(self.manual_reset)

        self.template_list.itemChanged.connect(self._on_template_item_changed)
        self.import_tmpl_btn.clicked.connect(self._on_import_template)
        self.toggle_white_btn.clicked.connect(self._on_toggle_template_white_filter)
        self.del_tmpl_btn.clicked.connect(self._on_delete_template)

        self.browse_audio_btn.clicked.connect(self._on_browse_audio)
        self.restore_builtin_audio_btn.clicked.connect(self._on_restore_builtin_audio)
        self.audio_path_edit.textChanged.connect(self._on_audio_cfg_changed)
        self.start_sec_spin.valueChanged.connect(self._on_audio_cfg_changed)
        self.duration_sec_spin.valueChanged.connect(self._on_audio_cfg_changed)
        self.fadeout_sec_spin.valueChanged.connect(self._on_audio_cfg_changed)
        self.retrigger_combo.currentIndexChanged.connect(self._on_audio_cfg_changed)
        self.volume_slider.valueChanged.connect(self._on_volume_changed)
        self.test_audio_btn.clicked.connect(self._on_test_audio)
        self.stop_audio_btn.clicked.connect(self._audio.stop)

        self.sim_plus_one_btn.clicked.connect(self._on_sim_plus_one)
        self.sim_plus_two_btn.clicked.connect(self._on_sim_plus_two)
        self.sim_zero_reset_btn.clicked.connect(self._on_sim_zero_reset)
        self.test_builtin_img_btn.clicked.connect(self._on_test_builtin_image)
        self.test_local_img_btn.clicked.connect(self._on_test_local_image)

    def _apply_config_to_ui(self) -> None:
        self._loading_ui = True
        try:
            self.profile_combo.clear()
            for name in self._config.profiles:
                self.profile_combo.addItem(name)
            self.profile_combo.setCurrentText(self._config.active_profile)

            self._apply_profile_to_ui(self._config.current_profile())

            # Global trigger
            t_idx = self.trigger_mode_combo.findData(self._config.trigger.mode)
            if t_idx >= 0:
                self.trigger_mode_combo.setCurrentIndex(t_idx)
            self.debounce_spin.setValue(self._config.trigger.debounce_frames)
            self.auto_reset_spin.setValue(self._config.trigger.auto_reset_sec)
            self.fps_spin.setValue(max(2, min(4, self._config.trigger.fps)))

            # Global audio
            if self._config.audio.file_path == BUILTIN_AUDIO_REL or not self._config.audio.file_path:
                self._config.audio.file_path = BUILTIN_AUDIO_REL
                self.audio_path_edit.setText(BUILTIN_AUDIO_DISPLAY)
            else:
                self.audio_path_edit.setText(self._config.audio.file_path)
            self.start_sec_spin.setValue(self._config.audio.start_sec)
            self.duration_sec_spin.setValue(self._config.audio.duration_sec)
            self.fadeout_sec_spin.setValue(self._config.audio.fadeout_sec)
            r_idx = self.retrigger_combo.findData(self._config.audio.retrigger_policy)
            if r_idx >= 0:
                self.retrigger_combo.setCurrentIndex(r_idx)
            vol_pct = int(round(self._config.audio.volume * 100))
            self.volume_slider.setValue(vol_pct)
            self.volume_label.setText(f"{vol_pct}%")
            self._audio.set_volume(self._config.audio.volume)

            self._simulator.configure(self._config.trigger)
            self._refresh_template_list()
        finally:
            self._loading_ui = False

    def _apply_profile_to_ui(self, prof: ProfileConfig) -> None:
        m_idx = self.mode_combo.findData(prof.mode)
        if m_idx >= 0:
            self.mode_combo.setCurrentIndex(m_idx)
        s_idx = self.screencap_combo.findData(prof.screencap_method)
        if s_idx >= 0:
            self.screencap_combo.setCurrentIndex(s_idx)
        self.screencap_combo.setEnabled(prof.mode == "win32")

        t_int = int(round(prof.threshold * 100))
        self.threshold_slider.setValue(max(40, min(98, t_int)))
        self.threshold_val_label.setText(f"{prof.threshold:.2f}")
        self.roi_info_label.setText(
            f"ROI: [{prof.roi_rel[0]:.2f}, {prof.roi_rel[1]:.2f}, {prof.roi_rel[2]:.2f}, {prof.roi_rel[3]:.2f}]"
        )
        self._select_matching_target(prof.target_name)

    def _select_matching_target(self, target_name: str) -> None:
        if not target_name:
            return
        for i in range(self.device_combo.count()):
            if target_name.lower() in self.device_combo.itemText(i).lower():
                self.device_combo.setCurrentIndex(i)
                return

    def _refresh_template_list(self) -> None:
        self.template_list.blockSignals(True)
        self.template_list.clear()
        cf_labels = {"red": "红色过滤", "white": "白色过滤", "none": "无颜色过滤"}
        for entry in self._config.templates:
            tag = "内置" if entry.builtin else "自定义"
            cf = cf_labels.get(entry.color_filter, "无颜色过滤")
            item = QListWidgetItem(f"[{tag}] {entry.name} ({cf})")
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if entry.enabled else Qt.CheckState.Unchecked)
            self.template_list.addItem(item)
        self.template_list.blockSignals(False)

    def _load_active_template_specs(self) -> list[TemplateSpec]:
        specs: list[TemplateSpec] = []
        for entry in self._config.templates:
            if not entry.enabled:
                continue
            p = resolve_resource_path(entry.path)
            spec = TemplateSpec.from_file(
                name=entry.name,
                path=p,
                color_filter=entry.color_filter,
                multi_scale=entry.multi_scale,
            )
            if spec is not None:
                specs.append(spec)
        return specs

    @Slot(str)
    def _on_profile_changed(self, name: str) -> None:
        if self._loading_ui or not name or name not in self._config.profiles:
            return
        self._config.active_profile = name
        self._loading_ui = True
        try:
            self._apply_profile_to_ui(self._config.current_profile())
        finally:
            self._loading_ui = False
        self._push_runtime_params_to_worker()

    @Slot()
    def _on_new_profile(self) -> None:
        name, ok = QInputDialog.getText(self, "新建预设", "请输入预设名称:")
        name = name.strip()
        if not ok or not name:
            return
        if name in self._config.profiles:
            QMessageBox.warning(self, "提示", "该预设名称已存在。")
            return
        cur = self._config.current_profile()
        self._config.profiles[name] = ProfileConfig(
            mode=cur.mode,
            target_name=cur.target_name,
            screencap_method=cur.screencap_method,
            roi_rel=list(cur.roi_rel),
            threshold=cur.threshold,
        )
        self._config.active_profile = name
        self._apply_config_to_ui()

    @Slot()
    def _on_delete_profile(self) -> None:
        if len(self._config.profiles) <= 1:
            QMessageBox.information(self, "提示", "至少保留一个配置预设。")
            return
        name = self._config.active_profile
        self._config.profiles.pop(name, None)
        self._config.active_profile = next(iter(self._config.profiles))
        self._apply_config_to_ui()

    @Slot()
    def _on_save_clicked(self) -> None:
        self._config_mgr.save(self._config)
        self.status_label.setText(f"当前状态: 配置已保存到 {self._config_mgr.path.name}")

    @Slot()
    def _on_mode_changed(self) -> None:
        if self._loading_ui:
            return
        prof = self._config.current_profile()
        prof.mode = str(self.mode_combo.currentData())
        self.screencap_combo.setEnabled(prof.mode == "win32")
        self.refresh_targets()

    @Slot()
    def _on_profile_field_edited(self) -> None:
        if self._loading_ui:
            return
        prof = self._config.current_profile()
        prof.screencap_method = str(self.screencap_combo.currentData() or "FramePool")

    @Slot()
    def _on_device_changed(self) -> None:
        if self._loading_ui:
            return
        data = self.device_combo.currentData()
        prof = self._config.current_profile()
        if isinstance(data, WindowInfo):
            prof.target_name = data.window_name
        elif isinstance(data, AdbDeviceInfo):
            prof.target_name = data.name

    @Slot()
    def refresh_targets(self) -> None:
        mode = str(self.mode_combo.currentData() or "win32")
        self.device_combo.clear()
        try:
            if mode == "win32":
                self._windows = list_win32_windows(include_empty=False)
                for w in self._windows:
                    self.device_combo.addItem(w.display_label, w)
                self.status_label.setText(f"当前状态: 已发现 {len(self._windows)} 个桌面窗口")
            else:
                self._adb_devices = list_adb_devices()
                for d in self._adb_devices:
                    self.device_combo.addItem(d.display_label, d)
                self.status_label.setText(f"当前状态: 已发现 {len(self._adb_devices)} 台 ADB 设备")
        except Exception as exc:
            self.status_label.setText(f"当前状态: 设备扫描失败 ({exc})")
        self._select_matching_target(self._config.current_profile().target_name)

    def _open_selected_session(self) -> ReadOnlyCaptureSession | None:
        data = self.device_combo.currentData()
        if data is None:
            QMessageBox.warning(self, "未选择目标", "请先点击「刷新列表」并选择游戏窗口或模拟器设备。")
            return None
        session = ReadOnlyCaptureSession()
        mode = str(self.mode_combo.currentData() or "win32")
        if mode == "win32" and isinstance(data, WindowInfo):
            method = str(self.screencap_combo.currentData() or "FramePool")
            if not session.connect_win32(data, method):
                QMessageBox.warning(self, "连接失败", "Win32 窗口连接失败，可尝试切换截图方式（如 DXGI_DesktopDup 或 PrintWindow）。")
                return None
            return session
        if mode == "adb" and isinstance(data, AdbDeviceInfo):
            if not session.connect_adb(data):
                QMessageBox.warning(self, "连接失败", "ADB 模拟器连接失败，请确认模拟器已启动并开启 ADB 调试。")
                return None
            return session
        return None

    @Slot()
    def _on_grab_single_preview(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            QMessageBox.information(self, "提示", "监控运行中，当前画面已实时刷新。")
            return
        session = self._open_selected_session()
        if session is None:
            return
        try:
            raw = session.grab_frame()
        finally:
            session.close()
        if raw is None:
            QMessageBox.warning(self, "抓图失败", "未能抓到画面，请尝试切换 Win32 截图方式或确认窗口未最小化。")
            return
        norm = normalize_frame(raw, target_short_side=720)
        if norm is None:
            return
        self._last_normalized_frame = norm
        self._show_preview_pixmap(norm)
        self.status_label.setText(f"当前状态: 已抓取单帧 ({norm.shape[1]}×{norm.shape[0]})，可直接框选 ROI")

    def _show_preview_pixmap(self, bgr: np.ndarray) -> None:
        pix = bgr_to_pixmap(bgr)
        scaled = pix.scaled(
            self.preview_label.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.preview_label.setPixmap(scaled)

    @Slot()
    def _on_toggle_monitoring(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._stop_monitoring()
        else:
            self._start_monitoring()

    def _start_monitoring(self) -> None:
        specs = self._load_active_template_specs()
        if not specs:
            QMessageBox.warning(self, "缺少模板", "请至少启用一张淘汰图标模板后再开始监控。")
            return

        session = self._open_selected_session()
        if session is None:
            return

        prof = self._config.current_profile()
        detector = EliminationDetector(specs)
        worker = CaptureWorker(
            session=session,
            detector=detector,
            roi_rel=prof.roi_rel,
            threshold=prof.threshold,
            trigger_cfg=self._config.trigger,
        )
        worker.frame_processed.connect(self._on_frame_processed)
        worker.triggered.connect(self._on_elimination_triggered)
        worker.capture_error.connect(self._on_capture_error)
        worker.finished.connect(self._on_worker_finished)

        self._worker = worker
        worker.start()

        self.toggle_btn.setText("停止监控")
        self.toggle_btn.setObjectName("dangerBtn")
        self.toggle_btn.style().unpolish(self.toggle_btn)
        self.toggle_btn.style().polish(self.toggle_btn)
        self.status_label.setText("当前状态: 监控运行中...")

    def _stop_monitoring(self) -> None:
        if self._worker is not None:
            self._worker.stop_worker()
            self._worker.wait(2500)
            self._worker = None
        self.toggle_btn.setText("开始监控")
        self.toggle_btn.setObjectName("primaryBtn")
        self.toggle_btn.style().unpolish(self.toggle_btn)
        self.toggle_btn.style().polish(self.toggle_btn)
        self.status_label.setText("当前状态: 已停止")

    @Slot()
    def _on_worker_finished(self) -> None:
        if self._worker is not None and not self._worker.isRunning():
            self._worker = None

    @Slot(object)
    def _on_frame_processed(self, snap: FrameSnapshot) -> None:
        self._last_normalized_frame = snap.normalized_frame
        if snap.annotated_roi is not None:
            self._show_preview_pixmap(snap.annotated_roi)
        elif snap.normalized_frame is not None:
            self._show_preview_pixmap(snap.normalized_frame)

        self.count_label.setText(f"当前淘汰数: {snap.confirmed_count} (瞬时 {snap.raw_count})")
        self.max_count_label.setText(f"本局最高: {snap.session_max_count}")
        self.score_label.setText(f"最高匹配度: {snap.max_score:.2f}")
        self.status_label.setText(f"当前状态: {snap.status_text}")

    @Slot(int)
    def _on_elimination_triggered(self, _confirmed_count: int) -> None:
        a = self._config.audio
        ok, err = self._audio.play_clip(
            file_path=a.file_path,
            start_sec=a.start_sec,
            duration_sec=a.duration_sec,
            fadeout_sec=a.fadeout_sec,
            volume=a.volume,
            retrigger_policy=a.retrigger_policy,
            is_trigger=True,
        )
        if not ok and err:
            self.status_label.setText(f"当前状态: 触发播放失败 - {err}")

    @Slot(str)
    def _on_capture_error(self, msg: str) -> None:
        self.status_label.setText(f"当前状态: {msg}")

    @Slot()
    def _on_select_roi(self) -> None:
        if self._last_normalized_frame is None:
            self._on_grab_single_preview()
        if self._last_normalized_frame is None:
            return
        prof = self._config.current_profile()
        dlg = RoiSelectorDialog(
            self._last_normalized_frame,
            mode="roi",
            initial_roi_rel=prof.roi_rel,
            parent=self,
        )
        if dlg.exec() and dlg.selected_roi_rel is not None:
            prof.roi_rel = dlg.selected_roi_rel
            self.roi_info_label.setText(
                f"ROI: [{prof.roi_rel[0]:.2f}, {prof.roi_rel[1]:.2f}, {prof.roi_rel[2]:.2f}, {prof.roi_rel[3]:.2f}]"
            )
            self._push_runtime_params_to_worker()
            self._config_mgr.save(self._config)

    @Slot()
    def _on_capture_template(self) -> None:
        if self._last_normalized_frame is None:
            self._on_grab_single_preview()
        if self._last_normalized_frame is None:
            return
        dlg = RoiSelectorDialog(self._last_normalized_frame, mode="template", parent=self)
        if not dlg.exec() or dlg.selected_patch_bgr is None:
            return

        patch = dlg.selected_patch_bgr
        color_filter = "red" if dlg.extract_red_mask else "none"
        if dlg.extract_red_mask:
            extracted = extract_red_icon_template(patch)
            if extracted is None:
                QMessageBox.warning(self, "提取失败", "未在框选区域检测到足够明显的红色图标像素，将改用原图保存并关闭颜色过滤。")
                to_save = patch
                color_filter = "none"
            else:
                to_save = extracted
        else:
            to_save = patch

        fname = f"tmpl_{int(time.time())}.png"
        out_path = get_user_templates_dir() / fname
        ok, buf = cv2.imencode(".png", to_save)
        if not ok:
            return
        buf.tofile(str(out_path))

        rel_str = str(Path("user_templates") / fname)
        self._config.templates.append(
            TemplateEntry(
                name=dlg.template_name,
                path=rel_str,
                enabled=True,
                color_filter=color_filter,
                multi_scale=True,
                builtin=False,
            )
        )
        self._refresh_template_list()
        self._push_runtime_params_to_worker()
        self._config_mgr.save(self._config)

    @Slot(int)
    def _on_threshold_changed(self, value: int) -> None:
        t = round(value / 100.0, 2)
        self.threshold_val_label.setText(f"{t:.2f}")
        if self._loading_ui:
            return
        self._config.current_profile().threshold = t
        self._push_runtime_params_to_worker()

    @Slot()
    def _on_trigger_cfg_changed(self) -> None:
        if self._loading_ui:
            return
        self._config.trigger.mode = str(self.trigger_mode_combo.currentData() or "incremental")
        self._config.trigger.debounce_frames = int(self.debounce_spin.value())
        self._config.trigger.auto_reset_sec = float(self.auto_reset_spin.value())
        self._config.trigger.fps = int(self.fps_spin.value())
        self._simulator.configure(self._config.trigger)
        self._push_runtime_params_to_worker()

    @Slot()
    def manual_reset(self) -> None:
        self._zero_sim_timer.stop()
        self._simulator.reset()
        if self._worker is not None:
            self._worker.reset_state()
        self._audio.stop()
        self.count_label.setText("当前淘汰数: 0")
        self.max_count_label.setText("本局最高: 0")
        self.status_label.setText("当前状态: 已手动重置本局 (F9)")

    @Slot(QListWidgetItem)
    def _on_template_item_changed(self, item: QListWidgetItem) -> None:
        row = self.template_list.row(item)
        if 0 <= row < len(self._config.templates):
            self._config.templates[row].enabled = item.checkState() == Qt.CheckState.Checked
            self._push_runtime_params_to_worker()

    @Slot()
    def _on_import_template(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "导入淘汰图标模板",
            "",
            "图片文件 (*.png *.jpg *.jpeg *.bmp)",
        )
        if not path_str:
            return
        src_path = Path(path_str)
        dst_name = f"import_{int(time.time())}_{src_path.name}"
        dst_path = get_user_templates_dir() / dst_name
        shutil.copy2(src_path, dst_path)

        self._config.templates.append(
            TemplateEntry(
                name=src_path.stem,
                path=str(Path("user_templates") / dst_name),
                enabled=True,
                color_filter="none",
                multi_scale=True,
                builtin=False,
            )
        )
        self._refresh_template_list()
        self._push_runtime_params_to_worker()
        self._config_mgr.save(self._config)

    @Slot()
    def _on_toggle_template_white_filter(self) -> None:
        row = self.template_list.currentRow()
        if 0 <= row < len(self._config.templates):
            entry = self._config.templates[row]
            order = ("red", "none", "white")
            cur = entry.color_filter if entry.color_filter in order else "none"
            entry.color_filter = order[(order.index(cur) + 1) % len(order)]
            self._refresh_template_list()
            self.template_list.setCurrentRow(row)
            self._push_runtime_params_to_worker()

    @Slot()
    def _on_delete_template(self) -> None:
        row = self.template_list.currentRow()
        if not (0 <= row < len(self._config.templates)):
            return
        entry = self._config.templates[row]
        if entry.builtin:
            QMessageBox.information(self, "提示", "内置默认模板不可删除，如需停用请取消左侧勾选。")
            return
        self._config.templates.pop(row)
        self._refresh_template_list()
        self._push_runtime_params_to_worker()
        self._config_mgr.save(self._config)

    @Slot()
    def _on_browse_audio(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "选择本地音频文件",
            "",
            "音频文件 (*.mp3 *.wav *.ogg);;所有文件 (*.*)",
        )
        if path_str:
            self.audio_path_edit.setText(path_str)

    @Slot()
    def _on_restore_builtin_audio(self) -> None:
        self._loading_ui = True
        try:
            self._config.audio.file_path = BUILTIN_AUDIO_REL
            self._config.audio.start_sec = 0.0
            self._config.audio.duration_sec = 0.0
            self._config.audio.fadeout_sec = 1.5
            self.audio_path_edit.setText(BUILTIN_AUDIO_DISPLAY)
            self.start_sec_spin.setValue(0.0)
            self.duration_sec_spin.setValue(0.0)
            self.fadeout_sec_spin.setValue(1.5)
        finally:
            self._loading_ui = False
        self.status_label.setText("当前状态: 已恢复内置「雨爱司凤版」(0.0s 起播，默认放完)")

    @Slot()
    def _on_audio_cfg_changed(self) -> None:
        if self._loading_ui:
            return
        raw_text = self.audio_path_edit.text().strip()
        if not raw_text or raw_text == BUILTIN_AUDIO_DISPLAY:
            self._config.audio.file_path = BUILTIN_AUDIO_REL
        else:
            self._config.audio.file_path = raw_text
        self._config.audio.start_sec = float(self.start_sec_spin.value())
        self._config.audio.duration_sec = float(self.duration_sec_spin.value())
        self._config.audio.fadeout_sec = float(self.fadeout_sec_spin.value())
        self._config.audio.retrigger_policy = str(self.retrigger_combo.currentData() or "interrupt")

    @Slot(int)
    def _on_volume_changed(self, value: int) -> None:
        self.volume_label.setText(f"{value}%")
        vol = max(0.0, min(1.0, value / 100.0))
        self._audio.set_volume(vol)
        if not self._loading_ui:
            self._config.audio.volume = vol

    @Slot()
    def _on_test_audio(self) -> None:
        a = self._config.audio
        ok, err = self._audio.play_clip(
            file_path=a.file_path,
            start_sec=a.start_sec,
            duration_sec=a.duration_sec,
            fadeout_sec=a.fadeout_sec,
            volume=a.volume,
            retrigger_policy="interrupt",
            is_trigger=False,
        )
        if not ok and err:
            QMessageBox.warning(self, "试听失败", err)
        else:
            self.status_label.setText("当前状态: 正在试听高潮片段...")

    def _apply_sim_event(self, ev, source_label: str) -> None:
        self.count_label.setText(f"当前淘汰数: {ev.confirmed_count} (瞬时 {ev.raw_count})")
        self.max_count_label.setText(f"本局最高: {ev.session_max_count}")
        if ev.auto_reset_triggered:
            self.status_label.setText(f"当前状态: {source_label} -> 已自动重置")
        elif ev.should_play:
            self.status_label.setText(f"当前状态: {source_label} -> 触发播放! (淘汰 {ev.confirmed_count} 人)")
            self._on_elimination_triggered(ev.confirmed_count)
        elif ev.locked:
            self.status_label.setText(f"当前状态: {source_label} -> 单局仅播一次已锁定")
        else:
            self.status_label.setText(f"当前状态: {source_label} -> 未新增淘汰，忽略播放")

    @Slot()
    def _on_sim_plus_one(self) -> None:
        self._zero_sim_timer.stop()
        self._simulator.configure(self._config.trigger)
        ev = self._simulator.simulate_delta(1)
        self._apply_sim_event(ev, "模拟淘汰 +1")

    @Slot()
    def _on_sim_plus_two(self) -> None:
        self._zero_sim_timer.stop()
        self._simulator.configure(self._config.trigger)
        ev = self._simulator.simulate_delta(2)
        self._apply_sim_event(ev, "模拟多人淘汰 +2")

    @Slot()
    def _on_sim_zero_reset(self) -> None:
        self._simulator.configure(self._config.trigger)
        self._on_zero_sim_tick()
        if not self._zero_sim_timer.isActive():
            self._zero_sim_timer.start()

    @Slot()
    def _on_zero_sim_tick(self) -> None:
        ev = self._simulator.tick_zero()
        if ev.auto_reset_triggered:
            self._zero_sim_timer.stop()
            self.count_label.setText("当前淘汰数: 0")
            self.max_count_label.setText("本局最高: 0")
            self.status_label.setText("当前状态: 模拟归零已达到时限，已自动重置本局")
        else:
            self.count_label.setText("当前淘汰数: 0 (归零倒计时中)")
            self.status_label.setText(
                f"当前状态: 模拟归零等待自动重置 ({self._config.trigger.auto_reset_sec:.1f}s)..."
            )

    @Slot()
    def _on_test_builtin_image(self) -> None:
        self.run_static_image_test(get_builtin_test_image_path())

    @Slot()
    def _on_test_local_image(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "选择用于测试识别的静态截图",
            "",
            "图片文件 (*.png *.jpg *.jpeg *.bmp)",
        )
        if path_str:
            self.run_static_image_test(path_str)

    def run_static_image_test(self, image_path: str | Path) -> None:
        self._zero_sim_timer.stop()
        p = Path(image_path)
        if not p.exists():
            QMessageBox.warning(self, "图片不存在", f"找不到测试图片: {p}")
            return
        data = np.fromfile(str(p), dtype=np.uint8)
        raw = cv2.imdecode(data, cv2.IMREAD_COLOR)
        if raw is None:
            QMessageBox.warning(self, "读取失败", f"无法解析图片文件: {p}")
            return

        specs = self._load_active_template_specs()
        if not specs:
            QMessageBox.warning(self, "缺少模板", "请至少启用一张淘汰图标模板后再进行识别测试。")
            return

        norm = normalize_frame(raw, target_short_side=720)
        if norm is None:
            return
        self._last_normalized_frame = norm

        prof = self._config.current_profile()
        detector = EliminationDetector(specs)
        det = detector.detect(norm, threshold=prof.threshold)
        annotated = draw_detections_on_roi(norm, det.boxes)
        if annotated is not None:
            self._show_preview_pixmap(annotated)
        self.score_label.setText(f"最高匹配度: {det.max_score:.2f}")

        self._simulator.configure(self._config.trigger)
        ev = self._simulator.feed_static_count(det.count)
        self._apply_sim_event(ev, f"静态图测试[{p.name}]")

    def _push_runtime_params_to_worker(self) -> None:
        if self._worker is None:
            return
        prof = self._config.current_profile()
        self._worker.update_runtime_params(
            roi_rel=prof.roi_rel,
            threshold=prof.threshold,
            trigger_cfg=self._config.trigger,
            templates=self._load_active_template_specs(),
        )

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self._zero_sim_timer.stop()
        self._stop_monitoring()
        self._audio.shutdown()
        try:
            self._config_mgr.save(self._config)
        except Exception:
            pass
        super().closeEvent(event)
