# -*- coding: utf-8 -*-
"""main.py —— 程序主入口与主窗口

结构：
    MainWindow    主窗口：顶部工具栏 + 左侧球员列表面板 + 右侧阵容画布
    PlayerDialog  球员新增/编辑对话框（姓名、号码、位置、头像、6 项属性等级）
    AvatarPreview 对话框内的头像预览控件
    main()        程序入口

运行：python main.py
"""

from __future__ import annotations

import json
import sys
import time
import zipfile
from pathlib import Path

from PyQt6.QtCore import QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import (
    QApplication, QButtonGroup, QComboBox, QDialog, QDialogButtonBox,
    QFileDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QLayout, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton,
    QScrollArea, QSizePolicy, QSpinBox, QVBoxLayout, QWidget,
)

from data_manager import (
    FORMATIONS, DataManager, LEVEL_COLORS, LEVELS, MODE_5, MODE_11, MODE_NAMES,
    POSITIONS, Player, STAT_KEYS, STAT_LABELS, normalize_stats,
)
from lineup_canvas import LineupCanvas
from player_card import PlayerCard, level_icon, paint_avatar
import theme as T

# 打包成 exe 后 __file__ 指向 PyInstaller 的临时解压目录，
# 必须改用 exe 所在目录，否则 data/ 会写进临时目录、程序退出即丢失。
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
# --------------------------------------------------------------------------- #
# 全局明亮主题样式表
# --------------------------------------------------------------------------- #
GLOBAL_QSS = """
/* ===== 全局：字体与文字色 ===== */
QWidget {
    font-family: "Microsoft YaHei UI", "Segoe UI", "PingFang SC";
    color: @INK_800@;
    font-size: @F14@px;
}
QMainWindow, QWidget#Root { background: @BG_200@; }

/* ===== 顶部工具栏：上白下淡蓝，底部一条细阴影 ===== */
QWidget#TopBar {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #ffffff, stop:0.60 #ffffff, stop:1 #f2f7fc);
    border-bottom: 1px solid #e1e9f3;
}
QLabel#BrandMark {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #3ede85, stop:0.46 #17a852, stop:1 #0d7c39);
    color: #ffffff;
    font-size: @F16@px;
    font-weight: 900;
    border-radius: 9px;
    padding: 6px 9px;
}
QLabel#BrandTitle { font-size: @F19@px; font-weight: 800; color: @INK_900@; letter-spacing: 1px; }
QLabel#BrandSub { font-size: @F12@px; color: @INK_300@; }

/* ===== 模式切换按钮 ===== */
QPushButton#ModeBtn {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #fdfefe, stop:1 #f1f7fd);
    color: @INK_500@;
    border: 1px solid @LINE_150@;
    border-radius: 9px;
    padding: 8px 18px;
    font-weight: 600;
}
QPushButton#ModeBtn:hover { background: #eaf2fb; color: @INK_800@; border-color: #c2d3e6; }
QPushButton#ModeBtn:checked {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #31cf74, stop:0.45 #16a34a, stop:1 #128043);
    color: #ffffff;
    border: 1px solid #0e7038;
}

/* ===== 主按钮：中段提亮做出"塑料高光" ===== */
QPushButton#PrimaryBtn {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #4ae18c, stop:0.42 #22bb5c, stop:1 #128043);
    color: #ffffff;
    border: 1px solid #0d7a3c;
    border-top: 1px solid #86efb0;
    border-radius: 9px;
    padding: 9px 20px;
    font-weight: 800;
}
QPushButton#PrimaryBtn:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #63eb9e, stop:0.42 #2bcc6a, stop:1 #16914a);
}
QPushButton#PrimaryBtn:pressed {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #14a24f, stop:1 #0d6d34);
}

QPushButton#GhostBtn {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #ffffff, stop:1 #f3f8fd);
    color: @INK_500@;
    border: 1px solid @LINE_150@;
    border-top: 1px solid #ffffff;
    border-radius: 9px;
    padding: 8px 16px;
}
QPushButton#GhostBtn:hover { background: #f1f7fd; color: @INK_900@; border-color: @LINE_200@; }

QLabel#SaveHint { color: @INK_300@; font-size: @F12@px; }

/* ===== 左侧球员库面板 ===== */
QWidget#SidePanel {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 @BG_100@, stop:1 #f7fafd);
    border-right: 1px solid #e2eaf3;
}
QLabel#PanelTitle { font-size: @F16@px; font-weight: 700; color: @INK_900@; }
QLabel#CountBadge {
    background: @BRAND_TINT@; color: #118248;
    border-radius: 9px; padding: 2px 9px; font-size: @F12@px; font-weight: 700;
}
QLineEdit#Search {
    background: #ffffff;
    border: 1px solid #dae4f0;
    border-radius: 9px;
    padding: 8px 12px;
    color: @INK_800@;
    selection-background-color: @BRAND@;
    selection-color: #ffffff;
}
QLineEdit#Search:focus { border: 1px solid @BRAND@; }
QLabel#EmptyHint { color: @INK_300@; font-size: @F12@px; padding: 30px 8px; }

/* ===== 球员库视图切换（列表 / 宫格） ===== */
QPushButton#ViewBtn {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffffff, stop:1 #f4f8fd);
    color: @INK_500@;
    border: 1px solid @LINE_150@;
    border-radius: 7px;
    font-size: @F12@px;
    font-weight: 600;
}
QPushButton#ViewBtn:hover { background: #eef5fd; color: @INK_900@; border-color: #c2d3e6; }
QPushButton#ViewBtn:checked {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #31cf74, stop:0.45 #16a34a, stop:1 #128043);
    color: #ffffff;
    border: 1px solid #0e7038;
}

/* ===== 滚动区与滚动条 ===== */
QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 9px; margin: 2px 0; }
QScrollBar::handle:vertical { background: @LINE_150@; border-radius: 4px; min-height: 32px; }
QScrollBar::handle:vertical:hover { background: #b2c2d4; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }

/* ===== 对话框 ===== */
QDialog { background: #ffffff; }
QLabel#FieldLabel { color: @INK_400@; font-size: @F12@px; }
QLabel#SectionTitle { color: @INK_900@; font-weight: 700; font-size: @F16@px; }
QLineEdit, QSpinBox, QComboBox, QPlainTextEdit {
    background: #f9fbfe;
    border: 1px solid @LINE_150@;
    border-radius: 8px;
    padding: 7px 10px;
    color: @INK_800@;
    min-height: 18px;
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus { border: 1px solid @BRAND@; }
QSpinBox::up-button, QSpinBox::down-button { width: 0; border: none; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView {
    background: #ffffff;
    border: 1px solid @LINE_150@;
    selection-background-color: #eaf4ff;
    selection-color: #0f172a;
    outline: none;
}
QPushButton#DialogBtn {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffffff, stop:1 #f3f8fd);
    color: @INK_600@;
    border: 1px solid @LINE_150@;
    border-radius: 8px;
    padding: 8px 20px;
    font-weight: 600;
}
QPushButton#DialogBtn:hover { background: #eaf2fb; }
QPushButton#DialogBtn[primary="true"] {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #4ae18c, stop:0.42 #22bb5c, stop:1 #128043);
    color: #ffffff;
    border: 1px solid #0f8a44;
}
QPushButton#DialogBtn[primary="true"]:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #63eb9e, stop:0.42 #2bcc6a, stop:1 #16914a);
}

/* ===== 菜单 / 提示 ===== */
QMenu { background: #ffffff; color: @INK_800@; border: 1px solid @CARD_BORDER@; padding: 6px; }
QMenu::item { padding: 7px 22px 7px 14px; border-radius: 6px; }
QMenu::item:selected { background: #eaf4ff; color: #0f172a; }
QMenu::item:disabled { color: @INK_300@; }

QToolTip {
    background: #ffffff; color: @INK_800@;
    border: 1px solid @CARD_BORDER@; padding: 5px 8px;
}
"""

# 把占位符替换成 theme 里的真实 token（QSS 用 str.replace，避免 f-string 与大括号冲突）
_QSS_TOKENS = {
    "@BRAND@": T.BRAND,
    "@BRAND_TINT@": T.BRAND_TINT,
    "@BG_100@": T.BG_100,
    "@BG_200@": T.BG_200,
    "@INK_900@": T.INK_900,
    "@INK_800@": T.INK_800,
    "@INK_600@": T.INK_600,
    "@INK_500@": T.INK_500,
    "@INK_400@": T.INK_400,
    "@INK_300@": T.INK_300,
    "@LINE_200@": T.LINE_200,
    "@LINE_150@": T.LINE_150,
    "@CARD_BORDER@": T.CARD_BORDER,
    "@F12@": str(T.FONT_SM),
    "@F14@": str(T.FONT_BASE),
    "@F16@": str(T.FONT_MD),
    "@F19@": str(T.FONT_LG),
}
for _k, _v in _QSS_TOKENS.items():
    GLOBAL_QSS = GLOBAL_QSS.replace(_k, _v)




# --------------------------------------------------------------------------- #
# 头像预览控件
# --------------------------------------------------------------------------- #

class AvatarPreview(QWidget):
    """对话框内 92x92 的圆角头像预览。"""

    def __init__(self, size: int = 92, parent: QWidget | None = None):
        super().__init__(parent)
        self._path = ""
        self._text = ""
        self.setFixedSize(size, size)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.size()

    def set_avatar(self, path: str, text: str = "") -> None:
        self._path = path
        self._text = text
        self.update()

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        paint_avatar(p, rect, 14.0, self._path, self._text)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(190, 208, 226, 170), 1.0))
        p.drawRoundedRect(rect, 14.0, 14.0)


# --------------------------------------------------------------------------- #
# 球员新增 / 编辑对话框
# --------------------------------------------------------------------------- #

class PlayerDialog(QDialog):
    """球员信息编辑框。

    字段：姓名、球衣号码、场上位置、头像（jpg/png）、6 项属性等级。
    通过 :meth:`get_data` 取回结果，由主窗口写入 DataManager。
    """

    def __init__(self, parent: QWidget | None = None, player: Player | None = None,
                 existing_numbers: set[int] | None = None):
        super().__init__(parent)
        self.player = player
        self.existing_numbers = existing_numbers or set()
        self.avatar_source = ""      # 本次新选择的本地图片路径
        self._avatar_abs = ""        # 已有头像的绝对路径

        self.setWindowTitle("编辑球员" if player else "新增球员")
        self.setModal(True)
        self.setMinimumWidth(470)

        self._build_ui()
        if player is not None:
            self._load_player(player)

    # ------------------------------------------------------------------ #
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(16)

        # ------- 顶部：头像 + 基础信息 -------
        top = QHBoxLayout()
        top.setSpacing(16)

        avatar_col = QVBoxLayout()
        avatar_col.setSpacing(8)
        self.preview = AvatarPreview(96)
        avatar_col.addWidget(self.preview, 0, Qt.AlignmentFlag.AlignHCenter)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        self.btn_pick = QPushButton("选择图片")
        self.btn_pick.setObjectName("DialogBtn")
        self.btn_pick.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pick.setStyleSheet("padding:5px 10px;font-size:11px;")
        self.btn_pick.clicked.connect(self._pick_avatar)

        self.btn_clear = QPushButton("清除")
        self.btn_clear.setObjectName("DialogBtn")
        self.btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear.setStyleSheet("padding:5px 10px;font-size:11px;")
        self.btn_clear.clicked.connect(self._clear_avatar)

        btn_row.addWidget(self.btn_pick)
        btn_row.addWidget(self.btn_clear)
        avatar_col.addLayout(btn_row)
        top.addLayout(avatar_col)

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("例如：林浩然")
        self.name_edit.setMaxLength(16)
        self.name_edit.setMaximumWidth(230)

        self.number_spin = QSpinBox()
        self.number_spin.setRange(0, 99)
        self.number_spin.setValue(7)
        self.number_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.number_spin.setMaximumWidth(230)

        self.position_combo = QComboBox()
        self.position_combo.addItems(POSITIONS)
        self.position_combo.setMaximumWidth(230)

        form.addRow(self._label("姓名"), self.name_edit)
        form.addRow(self._label("球衣号码"), self.number_spin)
        form.addRow(self._label("场上位置"), self.position_combo)
        top.addLayout(form, 1)
        root.addLayout(top)

        # ------- 属性等级 -------
        root.addWidget(self._section_title("属性等级（S 最高 → E 最低）"))

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        self.stat_combos: dict[str, QComboBox] = {}
        for i, key in enumerate(STAT_KEYS):
            row, col = divmod(i, 2)
            combo = QComboBox()
            for level in LEVELS:
                combo.addItem(level_icon(LEVEL_COLORS[level], 13), level)
            combo.setCurrentIndex(LEVELS.index("C"))
            combo.setMinimumWidth(96)
            combo.setMaximumWidth(150)
            self.stat_combos[key] = combo
            grid.addWidget(self._label(STAT_LABELS[key]), row, col * 2)
            grid.addWidget(combo, row, col * 2 + 1)
        root.addLayout(grid)

        # ------- 特殊能力 / 注解（自由文本，可留空） -------
        root.addWidget(self._section_title("特殊能力 / 注解（自由填写，可留空）"))

        self.special_edit = QLineEdit()
        self.special_edit.setPlaceholderText("例：左脚弧线任意球 / 门前抢点嗅觉 / 后场长传调度")
        self.special_edit.setMaxLength(24)
        root.addWidget(self.special_edit)

        self.note_edit = QPlainTextEdit()
        self.note_edit.setPlaceholderText("注解：球探报告、习惯动作、伤病与体能备注…（可多行）")
        self.note_edit.setFixedHeight(64)
        root.addWidget(self.note_edit)

        root.addStretch(1)

        # ------- 按钮 -------
        btn_box = QDialogButtonBox()
        self.btn_ok = btn_box.addButton("保存", QDialogButtonBox.ButtonRole.AcceptRole)
        self.btn_ok.setObjectName("DialogBtn")
        self.btn_ok.setProperty("primary", True)
        self.btn_ok.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel = btn_box.addButton("取消", QDialogButtonBox.ButtonRole.RejectRole)
        self.btn_cancel.setObjectName("DialogBtn")
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_box.accepted.connect(self._on_accept)
        btn_box.rejected.connect(self.reject)
        root.addWidget(btn_box)

    @staticmethod
    def _label(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("FieldLabel")
        return lbl

    @staticmethod
    def _section_title(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("SectionTitle")
        return lbl

    # ------------------------------------------------------------------ #
    def _load_player(self, player: Player) -> None:
        self.name_edit.setText(player.name)
        self.number_spin.setValue(player.number)
        idx = self.position_combo.findText(player.position)
        if idx >= 0:
            self.position_combo.setCurrentIndex(idx)
        for key, combo in self.stat_combos.items():
            lv = player.level_of(key)
            combo.setCurrentIndex(LEVELS.index(lv) if lv in LEVELS else LEVELS.index("E"))

        self.special_edit.setText(player.special)
        self.note_edit.setPlainText(player.note)

        # 已有头像
        parent = self.parent()
        if isinstance(parent, QMainWindow) and hasattr(parent, "dm"):
            self._avatar_abs = parent.dm.avatar_abs(player)   # type: ignore[attr-defined]
        self.preview.set_avatar(self._avatar_abs, player.name)
        self.name_edit.textChanged.connect(lambda t: self.preview.set_avatar(
            self.avatar_source or self._avatar_abs, t))

    def _pick_avatar(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择球员头像", str(BASE_DIR), "图片文件 (*.png *.jpg *.jpeg)"
        )
        if not path:
            return
        self.avatar_source = path
        self.preview.set_avatar(path, self.name_edit.text())

    def _clear_avatar(self) -> None:
        self.avatar_source = ""
        self._avatar_abs = ""
        self.preview.set_avatar("", self.name_edit.text())

    # ------------------------------------------------------------------ #
    def _on_accept(self) -> None:
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "信息不完整", "请填写球员姓名。")
            self.name_edit.setFocus()
            return
        number = self.number_spin.value()
        if number in self.existing_numbers:
            QMessageBox.warning(self, "号码冲突", f"号码 {number} 已被其他球员占用，请更换。")
            self.number_spin.setFocus()
            return
        self.accept()

    def get_data(self) -> dict:
        """返回可直接传给 DataManager 的参数字典。"""
        return {
            "name": self.name_edit.text().strip(),
            "number": self.number_spin.value(),
            "position": self.position_combo.currentText(),
            "stats": normalize_stats({k: c.currentText() for k, c in self.stat_combos.items()}),
            "avatar_source": self.avatar_source,
            "special": self.special_edit.text().strip(),
            "note": self.note_edit.toPlainText().strip(),
        }


# --------------------------------------------------------------------------- #
# 主窗口
# --------------------------------------------------------------------------- #

class MainWindow(QMainWindow):
    """三区布局主窗口：顶部工具栏 / 左侧球员库 / 右侧阵容画布。"""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("FC SQUAD · 足球球员卡与阵容管理")
        self.resize(1380, 880)
        self.setMinimumSize(1120, 720)

        # 数据层
        self.dm = DataManager(DATA_DIR)
        self.dm.load()

        self.selected_id: str = ""
        self.cards: dict[str, PlayerCard] = {}
        #: 左侧球员库的展示方式："list" 单列大卡 / "grid" 宫格缩略卡
        self.view_mode: str = "list"

        self._build_ui()

        # 把数据灌入界面
        self.canvas.set_players(self.dm.players)
        self.canvas.set_lineup(self.dm.lineups, self.dm.mode, self.dm.formations)
        self._sync_mode_buttons(self.dm.mode)
        self._refresh_cards()
        self.save_label.setText("数据已加载")

    # ------------------------------------------------------------------ #
    # 界面搭建
    # ------------------------------------------------------------------ #
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("Root")
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        root_layout.addWidget(self._build_topbar())

        content = QHBoxLayout()
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(0)
        content.addWidget(self._build_side_panel())

        self.canvas = LineupCanvas(self.dm.avatar_abs)
        self.canvas.lineup_changed.connect(self._on_lineup_changed)
        self.canvas.formation_changed.connect(self._on_formation_changed)
        content.addWidget(self.canvas, 1)

        root_layout.addLayout(content, 1)
        self.setCentralWidget(root)

    def _build_topbar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("TopBar")
        bar.setFixedHeight(74)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(20, 0, 20, 0)
        layout.setSpacing(14)

        mark = QLabel("FC")
        mark.setObjectName("BrandMark")
        mark.setFixedHeight(34)
        layout.addWidget(mark, 0, Qt.AlignmentFlag.AlignVCenter)

        # 标题用一个固定高度的容器包住，避免 QVBoxLayout 被拉伸导致两行分离
        brand = QWidget()
        brand.setFixedHeight(42)
        title_col = QVBoxLayout(brand)
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(2)
        title = QLabel("FC SQUAD")
        title.setObjectName("BrandTitle")
        title.setFixedHeight(22)
        sub = QLabel("足球球员卡与阵容管理")
        sub.setObjectName("BrandSub")
        sub.setFixedHeight(16)
        title_col.addWidget(title)
        title_col.addWidget(sub)
        layout.addWidget(brand, 0, Qt.AlignmentFlag.AlignVCenter)

        layout.addStretch(1)

        # 模式切换（互斥按钮组）
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        self.btn_mode_11 = QPushButton("十一人制")
        self.btn_mode_5 = QPushButton("五人制")
        for btn, mode in ((self.btn_mode_11, MODE_11), (self.btn_mode_5, MODE_5)):
            btn.setObjectName("ModeBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.mode_group.addButton(btn)
            layout.addWidget(btn)
        self.btn_mode_11.clicked.connect(lambda: self._switch_mode(MODE_11))
        self.btn_mode_5.clicked.connect(lambda: self._switch_mode(MODE_5))

        sep = QFrame()
        sep.setFixedWidth(1)
        sep.setStyleSheet("background:#e2e9f2;")
        sep.setFixedHeight(28)
        layout.addWidget(sep)

        self.btn_add = QPushButton("+  新增球员")
        self.btn_add.setObjectName("PrimaryBtn")
        self.btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add.clicked.connect(self._add_player)
        layout.addWidget(self.btn_add)

        self.btn_clear = QPushButton("清空阵容")
        self.btn_clear.setObjectName("GhostBtn")
        self.btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear.clicked.connect(self._clear_lineup)
        layout.addWidget(self.btn_clear)

        # 数据备份：导出 / 导入整库（含头像图片）
        self.btn_export = QPushButton("导出")
        self.btn_export.setObjectName("GhostBtn")
        self.btn_export.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export.setToolTip("导出整库备份（球员库 + 阵容 + 头像图片）为 zip")
        self.btn_export.clicked.connect(self._export_backup)
        layout.addWidget(self.btn_export)

        self.btn_import = QPushButton("导入")
        self.btn_import.setObjectName("GhostBtn")
        self.btn_import.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_import.setToolTip("从 zip 备份恢复球员库与阵容")
        self.btn_import.clicked.connect(self._import_backup)
        layout.addWidget(self.btn_import)

        self.save_label = QLabel("")
        self.save_label.setObjectName("SaveHint")
        self.save_label.setMinimumWidth(70)
        self.save_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.save_label)

        return bar

    def _build_side_panel(self) -> QWidget:
        panel = QWidget()
        panel.setObjectName("SidePanel")
        panel.setFixedWidth(362)

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(18, 18, 12, 18)
        layout.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(8)
        title = QLabel("球员库")
        title.setObjectName("PanelTitle")
        self.count_badge = QLabel("0")
        self.count_badge.setObjectName("CountBadge")
        head.addWidget(title)
        head.addWidget(self.count_badge)
        head.addStretch(1)

        # 视图切换：单列大卡 / 宫格缩略卡
        self.view_group = QButtonGroup(self)
        self.view_group.setExclusive(True)
        self.btn_view_list = QPushButton("列表")
        self.btn_view_grid = QPushButton("宫格")
        for btn, mode in ((self.btn_view_list, "list"), (self.btn_view_grid, "grid")):
            btn.setObjectName("ViewBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedSize(46, 26)
            self.view_group.addButton(btn)
            head.addWidget(btn)
        self.btn_view_list.setChecked(True)
        self.btn_view_list.clicked.connect(lambda: self._set_view("list"))
        self.btn_view_grid.clicked.connect(lambda: self._set_view("grid"))
        layout.addLayout(head)

        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("Search")
        self.search_edit.setPlaceholderText("搜索姓名 / 号码 / 位置…")
        self.search_edit.textChanged.connect(lambda _t: self._refresh_cards())
        layout.addWidget(self.search_edit)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout.addWidget(self.scroll, 1)

        # 初始按列表视图搭好容器（宫格切换时会重建）
        self.cards_container = QWidget()
        self.cards_layout = QVBoxLayout(self.cards_container)
        self._rebuild_cards_area()

        return panel

    def _rebuild_cards_area(self) -> None:
        """按当前 view_mode 重建滚动区的容器与布局（列表 = 单列，宫格 = 两列）。"""
        old = self.scroll.takeWidget()
        if old is not None:
            old.setParent(None)
            old.deleteLater()

        container = QWidget()
        if self.view_mode == "grid":
            layout: QLayout = QGridLayout(container)
            layout.setContentsMargins(6, 2, 10, 2)
            layout.setHorizontalSpacing(6)
            layout.setVerticalSpacing(10)
        else:
            layout = QVBoxLayout(container)
            layout.setContentsMargins(2, 2, 6, 2)
            layout.setSpacing(12)
        # 让布局自动维护容器最小高度（SetMinimumSize），
        # 否则 QScrollArea(widgetResizable=True) 会把内容压到视口高度。
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

        self.cards_container = container
        self.cards_layout = layout
        self.scroll.setWidget(container)

    def _set_view(self, mode: str) -> None:
        """切换球员库的展示方式。"""
        if mode == self.view_mode:
            return
        self.view_mode = mode
        self.btn_view_list.setChecked(mode == "list")
        self.btn_view_grid.setChecked(mode == "grid")
        self._rebuild_cards_area()
        self._refresh_cards()

    # ------------------------------------------------------------------ #
    # 球员列表刷新
    # ------------------------------------------------------------------ #
    def _refresh_cards(self) -> None:
        """按搜索词与当前阵容状态重建左侧卡片列表（列表 / 宫格两种排布）。"""
        bar = self.scroll.verticalScrollBar()
        keep = bar.value()

        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self.cards.clear()

        keyword = self.search_edit.text().strip().lower()
        on_field = set(self.dm.current_lineup(self.canvas.mode).values())

        visible = []
        for p in self.dm.players.values():
            haystack = f"{p.name} {p.number} {p.position}".lower()
            if keyword and keyword not in haystack:
                continue
            visible.append(p)
        visible.sort(key=lambda p: (POSITIONS.index(p.position) if p.position in POSITIONS else 99, p.number))

        self.count_badge.setText(str(len(visible)))
        grid = self.view_mode == "grid"
        cols = 2

        if visible:
            for idx, p in enumerate(visible):
                card = PlayerCard(p, self.dm.avatar_abs(p), compact=grid)
                card.set_on_field(p.id in on_field)
                card.set_selected(p.id == self.selected_id)
                # 入场错峰淡入：前 12 张依次浮现，之后立即显示（避免大库时等待过久）
                card.play_intro(min(idx, 12) * 26)
                card.clicked.connect(self._select_player)
                card.double_clicked.connect(self._edit_player)
                card.edit_requested.connect(self._edit_player)
                card.delete_requested.connect(self._delete_player)
                if grid:
                    self.cards_layout.addWidget(card, idx // cols, idx % cols,
                                                Qt.AlignmentFlag.AlignHCenter)
                else:
                    self.cards_layout.addWidget(card, 0, Qt.AlignmentFlag.AlignHCenter)
                self.cards[p.id] = card
        else:
            hint = QLabel("没有匹配的球员。\n点击右上角「+ 新增球员」创建新的卡面。")
            hint.setObjectName("EmptyHint")
            hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
            hint.setWordWrap(True)
            if grid:
                self.cards_layout.addWidget(hint, 0, 0, 1, cols)
            else:
                self.cards_layout.addWidget(hint)

        if not grid:
            self.cards_layout.addStretch(1)

        # 布局已设置 SetMinimumSize 约束，这里再主动刷新一次容器几何
        self.cards_layout.activate()
        self.cards_container.updateGeometry()
        self.cards_container.adjustSize()

        QTimer.singleShot(0, lambda: bar.setValue(min(keep, bar.maximum())))

    def _select_player(self, pid: str) -> None:
        """只在已建好的卡片之间切换选中态，避免重建控件打断拖拽。"""
        self.selected_id = pid
        for card in self.cards.values():
            card.set_selected(card.player.id == pid)

    # ------------------------------------------------------------------ #
    # 球员增删改
    # ------------------------------------------------------------------ #
    def _add_player(self) -> None:
        dlg = PlayerDialog(self, None, {p.number for p in self.dm.players.values()})
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.dm.add_player(**dlg.get_data())
            self._after_players_changed()
            self._mark_saved()

    def _edit_player(self, pid: str) -> None:
        player = self.dm.players.get(pid)
        if player is None:
            return
        numbers = {p.number for p in self.dm.players.values() if p.id != pid}
        dlg = PlayerDialog(self, player, numbers)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.dm.update_player(pid, **dlg.get_data())
            self._after_players_changed()
            self._mark_saved()

    def _delete_player(self, pid: str) -> None:
        player = self.dm.players.get(pid)
        if player is None:
            return
        box = QMessageBox(self)
        box.setWindowTitle("删除球员")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(f"确定删除球员「{player.name}」吗？\n该球员会同时从阵容中移除。")
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        if box.exec() != QMessageBox.StandardButton.Yes:
            return
        self.dm.delete_player(pid)
        if self.selected_id == pid:
            self.selected_id = ""
        self._after_players_changed()
        self._mark_saved()

    def _after_players_changed(self) -> None:
        """球员库变化后：同步画布与列表。"""
        self.canvas.set_players(self.dm.players)
        self.canvas.set_lineup(self.dm.lineups, self.canvas.mode, self.dm.formations)
        self._refresh_cards()

    # ------------------------------------------------------------------ #
    # 阵容 / 模式 / 阵型
    # ------------------------------------------------------------------ #
    def _on_lineup_changed(self, mode: str, lineup: dict) -> None:
        formation = self.canvas.formations.get(mode, "")
        self.dm.set_lineup(mode, lineup, formation)
        self._refresh_cards()          # 刷新"已上场"标记
        self._mark_saved()

    def _on_formation_changed(self, mode: str, name: str) -> None:
        """画布上切换阵型后，同步到数据层与左侧列表。"""
        self.dm.formations[mode] = name
        self.dm.save_lineup()
        self._refresh_cards()
        self._mark_saved()

    def _switch_mode(self, mode: str) -> None:
        self.canvas.set_mode(mode)
        self.dm.mode = mode
        self.dm.save_lineup()
        self._refresh_cards()
        self._mark_saved()

    def _sync_mode_buttons(self, mode: str) -> None:
        self.btn_mode_11.setChecked(mode == MODE_11)
        self.btn_mode_5.setChecked(mode == MODE_5)

    def _clear_lineup(self) -> None:
        if not self.dm.current_lineup(self.canvas.mode):
            return
        box = QMessageBox(self)
        box.setWindowTitle("清空阵容")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText("确定清空当前模式下的全部阵容位置吗？")
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        if box.exec() == QMessageBox.StandardButton.Yes:
            self.canvas.clear_lineup()

    # ------------------------------------------------------------------ #
    # 数据备份（导入 / 导出整库）
    # ------------------------------------------------------------------ #
    def _export_backup(self) -> None:
        """导出整库备份：球员库 + 两种阵容 + 全部头像，压成一个 zip。"""
        default = str(BASE_DIR / f"FC_SQUAD_backup_{time.strftime('%Y%m%d_%H%M')}.zip")
        path, _ = QFileDialog.getSaveFileName(self, "导出整库备份", default, "备份包 (*.zip)")
        if not path:
            return
        if not path.lower().endswith(".zip"):
            path += ".zip"
        try:
            info = self.dm.export_bundle(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "导出失败", f"无法写入备份文件：\n{exc}")
            return
        QMessageBox.information(
            self, "导出完成",
            f"已导出 {info['players']} 名球员、{info['avatars']} 张头像、"
            f"{info['slots']} 个阵容位置。\n\n{info['path']}",
        )
        self._mark_saved()

    def _import_backup(self) -> None:
        """从备份包恢复数据（会覆盖当前数据，恢复前自动备份旧数据）。"""
        path, _ = QFileDialog.getOpenFileName(
            self, "导入整库备份", str(BASE_DIR), "备份包 (*.zip *.json)"
        )
        if not path:
            return
        box = QMessageBox(self)
        box.setWindowTitle("确认导入")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText("导入会覆盖当前的球员库与阵容（头像也会被替换）。\n"
                    "当前数据会先自动备份到 data\\_before_import_时间戳\\。\n\n确定继续吗？")
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        if box.exec() != QMessageBox.StandardButton.Yes:
            return
        try:
            info = self.dm.import_bundle(path)
        except (ValueError, OSError, zipfile.BadZipFile, json.JSONDecodeError) as exc:
            QMessageBox.warning(self, "导入失败", f"备份包无法导入：\n{exc}")
            return

        # 用恢复后的数据重建界面
        self.selected_id = ""
        self.canvas.set_players(self.dm.players)
        self.canvas.set_lineup(self.dm.lineups, self.dm.mode, self.dm.formations)
        self._sync_mode_buttons(self.dm.mode)
        self._refresh_cards()
        self._mark_saved()
        QMessageBox.information(
            self, "导入完成",
            f"已恢复 {info['players']} 名球员、{info['avatars']} 张头像。\n\n"
            f"旧数据已备份到：\n{info['backup_dir']}",
        )

    def _mark_saved(self) -> None:
        self.save_label.setText(f"已自动保存 · {time.strftime('%H:%M:%S')}")


# --------------------------------------------------------------------------- #
# 入口
# --------------------------------------------------------------------------- #

def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("FC SQUAD")

    # 注册数字专用字体（Bahnschrift）；失败自动回退 Segoe UI
    T.init_display_family()
    app.setStyleSheet(GLOBAL_QSS)

    # 基础字体（QSS 无法覆盖的自绘控件依赖它）
    font = QFont("Microsoft YaHei UI")
    font.setPixelSize(13)
    app.setFont(font)

    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
