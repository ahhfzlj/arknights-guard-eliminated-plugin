DARK_QSS = """
QMainWindow, QDialog, QWidget {
    background-color: #16181d;
    color: #e6eaf0;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}

QGroupBox {
    background-color: #1e222a;
    border: 1px solid #2e3440;
    border-radius: 8px;
    margin-top: 10px;
    padding: 12px 10px 10px 10px;
    font-weight: 600;
    color: #88c0d0;
}

QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
}

QPushButton {
    background-color: #2b313c;
    color: #eceff4;
    border: 1px solid #3b4252;
    border-radius: 6px;
    padding: 6px 12px;
    min-height: 22px;
}

QPushButton:hover {
    background-color: #363e4d;
    border-color: #5e81ac;
}

QPushButton:pressed {
    background-color: #242933;
}

QPushButton#primaryBtn {
    background-color: #2d6cdf;
    border-color: #3f7ef0;
    color: #ffffff;
    font-weight: 600;
}

QPushButton#primaryBtn:hover {
    background-color: #3b7bec;
}

QPushButton#dangerBtn {
    background-color: #a8323a;
    border-color: #c2424a;
    color: #ffffff;
    font-weight: 600;
}

QPushButton#dangerBtn:hover {
    background-color: #bf3b44;
}

QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox {
    background-color: #14171c;
    color: #eceff4;
    border: 1px solid #353b48;
    border-radius: 5px;
    padding: 4px 8px;
    min-height: 22px;
}

QComboBox:focus, QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border-color: #5e81ac;
}

QComboBox QAbstractItemView {
    background-color: #1e222a;
    color: #eceff4;
    selection-background-color: #2d6cdf;
}

QListWidget {
    background-color: #14171c;
    border: 1px solid #2e3440;
    border-radius: 6px;
    padding: 4px;
}

QListWidget::item {
    padding: 4px 6px;
    border-radius: 4px;
}

QListWidget::item:selected {
    background-color: #2a3447;
}

QSlider::groove:horizontal {
    height: 6px;
    background: #2e3440;
    border-radius: 3px;
}

QSlider::handle:horizontal {
    background: #88c0d0;
    width: 14px;
    height: 14px;
    margin: -4px 0;
    border-radius: 7px;
}

QSlider::sub-page:horizontal {
    background: #5e81ac;
    border-radius: 3px;
}

QLabel#statValue {
    font-size: 16px;
    font-weight: 700;
    color: #a3be8c;
}

QLabel#previewBox {
    background-color: #0e1014;
    border: 1px dashed #3b4252;
    border-radius: 6px;
    color: #8b95a5;
}
"""
