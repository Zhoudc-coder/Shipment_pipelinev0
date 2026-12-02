"""统一 GUI 样式（配色 + QSS）。

风格：简约大气、卡片化、层次清晰、富有色彩（蓝主色 + 语义色）。
"""
from __future__ import annotations

# ---- 配色 ----
COLORS = {
    "bg": "#F4F6FB",
    "card": "#FFFFFF",
    "border": "#E3E8F0",
    "title": "#1E293B",
    "subtitle": "#64748B",
    "primary": "#2F6BFF",
    "primary_dark": "#1D4ED8",
    "primary_light": "#EAF1FF",
    "success": "#10B981",
    "failed": "#EF4444",
    "warning": "#F59E0B",
    "running": "#3B82F6",
    "pending": "#94A3B8",
    "unconfirmed": "#8B5CF6",
    "log_bg": "#0F172A",
    "log_fg": "#D7E0F0",
}

# 阶段状态 → (图标, 颜色, 中文)
STAGE_META = {
    "SUCCEEDED": ("✓", COLORS["success"], "已完成"),
    "FAILED": ("✗", COLORS["failed"], "失败"),
    "ABORTED": ("⊘", COLORS["failed"], "已中止"),
    "RUNNING": ("●", COLORS["running"], "执行中"),
    "UNCONFIRMED": ("⚠", COLORS["unconfirmed"], "待核查"),
    "PENDING": ("○", COLORS["pending"], "待执行"),
}

STAGE_NAMES = {"merge": "合并", "stack": "堆叠", "pack": "打包", "upload": "上传"}

APP_QSS = f"""
* {{
    font-family: "PingFang SC", "Microsoft YaHei", "Segoe UI", "Noto Sans CJK SC", sans-serif;
}}

QMainWindow, QWidget {{
    background-color: {COLORS["bg"]};
    color: {COLORS["title"]};
    font-size: 13px;
}}

/* ============ 顶部品牌标题 ============ */
QLabel#brandTitle {{
    font-size: 22px;
    font-weight: 800;
    color: {COLORS["title"]};
}}
QLabel#brandSubTitle {{
    font-size: 12px;
    color: {COLORS["subtitle"]};
}}

/* ============ Tab（QTabBar，与标题平行） ============ */
QTabBar {{
    background: transparent;
}}
QTabBar::tab {{
    background: transparent;
    color: {COLORS["subtitle"]};
    padding: 8px 22px;
    margin-right: 4px;
    border: none;
    border-bottom: 3px solid transparent;
    font-size: 14px;
    font-weight: 600;
}}
QTabBar::tab:selected {{
    color: {COLORS["primary"]};
    border-bottom: 3px solid {COLORS["primary"]};
}}
QTabBar::tab:hover:!selected {{
    color: {COLORS["title"]};
}}

/* ============ 卡片（QGroupBox） ============ */
QGroupBox {{
    background-color: {COLORS["card"]};
    border: 1px solid {COLORS["border"]};
    border-radius: 12px;
    margin-top: 14px;
    padding: 16px 14px 12px 14px;
    font-weight: 700;
    font-size: 13px;
    color: {COLORS["title"]};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 16px;
    padding: 0 8px;
    color: {COLORS["title"]};
}}
/* 紧凑卡片：上传参数仅需一行输入框多一点的高度 */
QGroupBox#compactBox {{
    margin-top: 4px;
    padding: 2px 12px 4px 12px;
}}
QGroupBox#compactBox::title {{
    left: 12px;
    padding: 0 6px;
}}

/* ============ 按钮 ============ */
QPushButton {{
    background-color: {COLORS["card"]};
    border: 1px solid {COLORS["border"]};
    border-radius: 8px;
    padding: 8px 18px;
    color: {COLORS["title"]};
    font-weight: 600;
}}
QPushButton:hover {{
    border-color: {COLORS["primary"]};
    color: {COLORS["primary"]};
    background-color: {COLORS["primary_light"]};
}}
QPushButton:pressed {{
    background-color: #DCE7FF;
}}
QPushButton:disabled {{
    background-color: #EEF1F6;
    color: #A5B0C0;
    border-color: {COLORS["border"]};
}}

/* 主按钮（浅蓝渐变，最深仅浅蓝，柔和不刺眼） */
QPushButton#primaryButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #EAF3FF, stop:1 #A9CDFF);
    color: #1E3A8A;
    border: 1px solid #BCD6FF;
    border-radius: 10px;
    padding: 12px 28px;
    font-size: 15px;
    font-weight: 800;
}}
QPushButton#primaryButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #F4F9FF, stop:1 #BBD8FF);
    border-color: #9CC4FF;
}}
QPushButton#primaryButton:pressed {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #DCEBFF, stop:1 #9CC4FF);
}}
QPushButton#primaryButton:disabled {{
    background: #F0F4FA;
    color: #A5B0C0;
    border: 1px solid {COLORS["border"]};
}}

/* 危险按钮 */
QPushButton#dangerButton {{
    background: {COLORS["failed"]};
    color: white;
    border: none;
    border-radius: 8px;
    padding: 8px 16px;
    font-weight: 700;
}}
QPushButton#dangerButton:hover {{
    background: #DC2626;
}}

/* ============ 输入控件 ============ */
QLineEdit, QComboBox, QDateTimeEdit, QDateEdit, QSpinBox {{
    background-color: {COLORS["card"]};
    border: 1px solid {COLORS["border"]};
    border-radius: 8px;
    padding: 7px 10px;
    min-height: 20px;
    selection-background-color: {COLORS["primary"]};
}}
QLineEdit:focus, QComboBox:focus, QDateTimeEdit:focus, QDateEdit:focus, QSpinBox:focus {{
    border: 2px solid {COLORS["primary"]};
}}
QLineEdit:read-only {{
    background-color: #F1F4F9;
    color: #5B6675;
}}
QComboBox::drop-down, QDateTimeEdit::drop-down, QDateEdit::drop-down {{
    border: none;
    width: 24px;
}}
QComboBox QAbstractItemView {{
    background-color: {COLORS["card"]};
    border: 1px solid {COLORS["border"]};
    border-radius: 8px;
    selection-background-color: {COLORS["primary_light"]};
    selection-color: {COLORS["title"]};
}}

/* ============ 日志（深色） ============ */
QTextEdit#logView, QPlainTextEdit#logView {{
    background-color: {COLORS["log_bg"]};
    color: {COLORS["log_fg"]};
    border: none;
    border-radius: 10px;
    padding: 10px;
    font-family: "SF Mono", "Consolas", "Courier New", monospace;
    font-size: 12px;
}}

/* ============ 阶段卡片 ============ */
QFrame#stageCard {{
    background-color: {COLORS["card"]};
    border: 1px solid {COLORS["border"]};
    border-radius: 12px;
}}
QLabel#stageName {{
    font-size: 13px;
    font-weight: 700;
    color: {COLORS["subtitle"]};
}}
QLabel#stageStatus {{
    font-size: 12px;
    font-weight: 700;
}}
QLabel#stageDetail {{
    font-size: 12px;
    color: #475569;
}}

/* ============ 模式切换（radio） ============ */
QRadioButton {{
    spacing: 8px;
    color: {COLORS["title"]};
    font-weight: 600;
}}
QRadioButton::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 9px;
    border: 2px solid {COLORS["border"]};
    background: {COLORS["card"]};
}}
QRadioButton::indicator:checked {{
    border: 5px solid {COLORS["primary"]};
    background: white;
}}

/* ============ 表格 ============ */
QTableWidget {{
    background-color: {COLORS["card"]};
    border: 1px solid {COLORS["border"]};
    border-radius: 10px;
    gridline-color: #EDF1F7;
    alternate-background-color: #F8FAFD;
}}
QHeaderView::section {{
    background-color: #F1F5FB;
    color: {COLORS["subtitle"]};
    border: none;
    border-bottom: 1px solid {COLORS["border"]};
    padding: 8px;
    font-weight: 700;
}}

/* ============ 滚动条 ============ */
QScrollBar:vertical {{
    background: transparent; width: 10px; margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: #C9D3E2; border-radius: 5px; min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{ background: #A9B7CC; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{
    background: transparent; height: 10px; margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: #C9D3E2; border-radius: 5px; min-width: 30px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
"""
