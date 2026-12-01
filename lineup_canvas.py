# -*- coding: utf-8 -*-
"""lineup_canvas.py —— 阵容展示画布

功能：
1. 绘制标准足球场俯视图（十一人制 / 五人制两种比例）；
2. 按阵型标注位置点（十一人制 4-3-3，五人制 2-1-1）；
3. 接收从左侧球员列表拖入的卡片（落点自动吸附最近位置）；
4. 点击位置点弹出下拉菜单，直接挑选球员 / 移除 / 替换；
5. 画布随窗口尺寸自动缩放并保持球场比例。

对外信号：lineup_changed(mode, lineup) —— 阵容发生变化时发出，由主窗口负责保存。
"""

from __future__ import annotations

import math
from typing import Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import QMimeData, QPoint, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor, QDrag, QFont, QFontMetricsF, QLinearGradient, QPainter,
    QPainterPath, QPen,
)
from PyQt6.QtWidgets import QApplication, QMenu, QWidget

from data_manager import (
    MODE_5, MODE_11, MODE_NAMES, POSITIONS, Player,
)
from player_card import paint_avatar

MIME_PLAYER_ID = "application/x-player-id"
MIME_SLOT = "application/x-slot"

# --------------------------------------------------------------------------- #
# 阵型定义：位置代码 / 中文名 / 归一化坐标(x 为球场长度方向, y 为宽度方向)
# --------------------------------------------------------------------------- #

Slot = Tuple[str, str, float, float]

SLOTS_11: List[Slot] = [
    ("GK",  "门将",   0.060, 0.50),
    ("LB",  "左后卫", 0.225, 0.15),
    ("LCB", "中后卫", 0.195, 0.38),
    ("RCB", "中后卫", 0.195, 0.62),
    ("RB",  "右后卫", 0.225, 0.85),
    ("LCM", "左中场", 0.455, 0.22),
    ("CM",  "中前卫", 0.425, 0.50),
    ("RCM", "右中场", 0.455, 0.78),
    ("LW",  "左边锋", 0.695, 0.19),
    ("ST",  "中锋",   0.735, 0.50),
    ("RW",  "右边锋", 0.695, 0.81),
]

SLOTS_5: List[Slot] = [
    ("GK", "门将",   0.070, 0.50),
    ("LD", "左后卫", 0.300, 0.28),
    ("RD", "右后卫", 0.300, 0.72),
    ("CM", "中场",   0.545, 0.50),
    ("ST", "前锋",   0.765, 0.50),
]

FORMATION: Dict[str, Dict] = {
    MODE_11: {"name": "4-3-3 阵型", "ratio": 105.0 / 68.0, "slots": SLOTS_11},
    MODE_5:  {"name": "2-1-1 阵型", "ratio": 40.0 / 20.0,  "slots": SLOTS_5},
}


class LineupCanvas(QWidget):
    """阵容画布控件。

    attributes:
        players          —— {球员 id: Player}
        lineups          —— 两种模式各自的阵容，{"11": {slot: pid}, "5": {...}}
        mode             —— 当前模式 "11" / "5"
        avatar_resolver  —— 回调，把 Player 解析为头像绝对路径（由 DataManager 提供）
    """

    lineup_changed = pyqtSignal(str, dict)   # (mode, lineup)
    mode_info = pyqtSignal(str)              # 阵型名称变化时通知（标题栏显示）

    def __init__(self, avatar_resolver: Callable[[Player], str], parent: QWidget | None = None):
        super().__init__(parent)
        self.avatar_resolver = avatar_resolver
        self.players: Dict[str, Player] = {}
        self.lineups: Dict[str, Dict[str, str]] = {MODE_11: {}, MODE_5: {}}
        self.mode: str = MODE_11

        self._hover_slot: Optional[str] = None
        self._press_slot: Optional[str] = None
        self._press_pos: Optional[QPoint] = None
        self._dragging = False

        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setMinimumSize(620, 440)

    # ------------------------------------------------------------------ #
    # 数据接口
    # ------------------------------------------------------------------ #
    def set_players(self, players: Dict[str, Player]) -> None:
        """更新球员库（新增/编辑/删除后调用）。"""
        self.players = dict(players)
        self.update()

    def set_lineup(self, lineups: Dict[str, Dict[str, str]], mode: str = MODE_11) -> None:
        """载入阵容配置与当前模式。"""
        self.lineups = {MODE_11: dict(lineups.get(MODE_11, {})),
                        MODE_5: dict(lineups.get(MODE_5, {}))}
        self.mode = mode if mode in (MODE_11, MODE_5) else MODE_11
        self._hover_slot = None
        self.update()

    def set_mode(self, mode: str) -> None:
        """切换十一人制 / 五人制。"""
        if mode not in (MODE_11, MODE_5) or mode == self.mode:
            return
        self.mode = mode
        self._hover_slot = None
        self._press_slot = None
        self.update()
        self.mode_info.emit(FORMATION[mode]["name"])

    def current_lineup(self) -> Dict[str, str]:
        return self.lineups[self.mode]

    def clear_lineup(self) -> None:
        """清空当前模式的阵容。"""
        if not self.lineups[self.mode]:
            return
        self.lineups[self.mode] = {}
        self.update()
        self.lineup_changed.emit(self.mode, self.current_lineup())

    # ------------------------------------------------------------------ #
    # 布局计算
    # ------------------------------------------------------------------ #
    def _layout(self) -> Dict:
        """根据控件当前尺寸计算球场矩形、卡片尺寸以及各位置点的像素坐标。"""
        spec = FORMATION[self.mode]
        margin = 18.0
        header_h = 48.0

        area = QRectF(margin, header_h,
                      max(10.0, self.width() - 2 * margin),
                      max(10.0, self.height() - header_h - margin))

        # 为卡片半宽留出边距，避免卡面压出画布
        inner = area.adjusted(54, 46, -54, -46)
        if inner.width() < 40 or inner.height() < 40:
            inner = area

        ratio = spec["ratio"]
        fw = inner.width()
        fh = fw / ratio
        if fh > inner.height():
            fh = inner.height()
            fw = fh * ratio

        field = QRectF(inner.center().x() - fw / 2.0,
                       inner.center().y() - fh / 2.0, fw, fh)

        card_w = max(56.0, min(94.0, fh * 0.145))
        card_h = card_w * 1.26

        points = {
            code: QPointF(field.left() + x * fw, field.top() + y * fh)
            for code, _label, x, y in spec["slots"]
        }
        return {"field": field, "card_w": card_w, "card_h": card_h,
                "points": points, "area": area}

    def _slot_at(self, pos: QPointF) -> Optional[str]:
        """返回距离鼠标最近且足够近的位置代码，没有则 None。"""
        layout = self._layout()
        best_code, best_dist = None, 1e9
        for code, pt in layout["points"].items():
            d = math.hypot(pos.x() - pt.x(), pos.y() - pt.y())
            if d < best_dist:
                best_code, best_dist = code, d
        if best_code is not None and best_dist <= layout["card_w"] * 1.15:
            return best_code
        return None

    # ------------------------------------------------------------------ #
    # 绘制
    # ------------------------------------------------------------------ #
    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        self._draw_background(p)
        layout = self._layout()
        self._draw_header(p, layout)
        self._draw_pitch(p, layout["field"], layout)

        lineup = self.current_lineup()
        # 先画空位圈，再画球员卡（保证卡面在上层）
        for code, _label, _x, _y in FORMATION[self.mode]["slots"]:
            if code not in lineup or lineup.get(code) not in self.players:
                self._draw_empty_slot(p, layout["points"][code], code, layout)

        for code, _label, _x, _y in FORMATION[self.mode]["slots"]:
            pid = lineup.get(code)
            player = self.players.get(pid) if pid else None
            if player is None:
                continue
            self._draw_mini_card(p, layout["points"][code], layout, player, code)

    def _draw_background(self, p: QPainter) -> None:
        """画布底色 + 四角暗角。"""
        bg = QLinearGradient(0, 0, 0, self.height())
        bg.setColorAt(0.0, QColor("#0b1119"))
        bg.setColorAt(1.0, QColor("#0a0f15"))
        p.fillRect(self.rect(), bg)

        glow = QLinearGradient(0, 0, self.width(), self.height())
        glow.setColorAt(0.0, QColor(34, 197, 94, 14))
        glow.setColorAt(0.5, QColor(0, 0, 0, 0))
        glow.setColorAt(1.0, QColor(52, 152, 219, 12))
        p.fillRect(self.rect(), glow)

    def _draw_header(self, p: QPainter, layout: Dict) -> None:
        """顶部标题：阵型名称 + 上场人数 + 操作提示。"""
        spec = FORMATION[self.mode]
        title_font = QFont("Microsoft YaHei UI")
        title_font.setPixelSize(19)
        title_font.setWeight(QFont.Weight.Bold)
        p.setFont(title_font)
        p.setPen(QColor("#eaf3fc"))
        x0 = 22
        p.drawText(QRectF(x0, 14, 300, 26),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   spec["name"])

        sub_font = QFont("Microsoft YaHei UI")
        sub_font.setPixelSize(11)
        p.setFont(sub_font)
        p.setPen(QColor("#7d90a6"))
        fm = QFontMetricsF(title_font)
        p.drawText(QRectF(x0 + fm.horizontalAdvance(spec["name"]) + 54, 14, 300, 26),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   MODE_NAMES[self.mode])

        # 右侧：已上场人数 / 操作提示（窄窗口下只保留人数，避免文字挤压）
        lineup = self.current_lineup()
        filled = sum(1 for pid in lineup.values() if pid in self.players)
        total = len(spec["slots"])
        p.setPen(QColor("#93a7bc"))
        if self.width() >= 880:
            text = f"已上场 {filled}/{total}  ·  拖拽球员卡到位置，或点击位置选择球员"
        else:
            text = f"已上场 {filled}/{total}"
        p.drawText(QRectF(self.width() - 420, 14, 398, 26),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, text)

        # 分隔线
        p.setPen(QPen(QColor(255, 255, 255, 26), 1))
        p.drawLine(QPointF(22, 46), QPointF(self.width() - 22, 46))

    # ---------------- 球场 ---------------- #
    def _draw_pitch(self, p: QPainter, r: QRectF, layout: Dict) -> None:
        """绘制标准足球场俯视图（草地、条纹、中线、中圈、禁区、球门、角弧）。"""
        fw, fh = r.width(), r.height()
        cx, cy = r.center().x(), r.center().y()

        # 外发光
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 120))
        p.drawRoundedRect(r.adjusted(-8, -8, 8, 8), 14, 14)

        # 草地渐变
        grass = QLinearGradient(r.topLeft(), r.bottomLeft())
        grass.setColorAt(0.0, QColor("#1e4530"))
        grass.setColorAt(0.55, QColor("#183a28"))
        grass.setColorAt(1.0, QColor("#122c1e"))
        p.setBrush(grass)
        p.drawRect(r)

        p.save()
        clip = QPainterPath()
        clip.addRect(r)
        p.setClipPath(clip)

        # 草坪条纹
        stripes = 9
        sw = fw / stripes
        p.setBrush(QColor(255, 255, 255, 16))
        for i in range(0, stripes, 2):
            p.drawRect(QRectF(r.left() + i * sw, r.top(), sw, fh))

        # 线条画笔
        line_w = max(1.1, fh / 620.0 * 1.45)
        pen = QPen(QColor(255, 255, 255, 135))
        pen.setWidthF(line_w)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

        # 边线 + 中线
        p.drawRect(r)
        p.drawLine(QPointF(cx, r.top()), QPointF(cx, r.bottom()))

        circle_r = (9.15 / 105.0) * fw if self.mode == MODE_11 else (3.0 / 40.0) * fw
        p.drawEllipse(QPointF(cx, cy), circle_r, circle_r)

        # 中圈点
        p.setBrush(QColor(255, 255, 255, 135))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy), line_w * 1.7, line_w * 1.7)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

        if self.mode == MODE_11:
            box_d = (16.5 / 105.0) * fw          # 大禁区深度
            box_w = (40.32 / 68.0) * fh          # 大禁区宽度
            small_d = (5.5 / 105.0) * fw         # 小禁区深度
            small_w = (18.32 / 68.0) * fh        # 小禁区宽度
            spot_d = (11.0 / 105.0) * fw         # 点球点距离
            goal_w = (7.32 / 68.0) * fh          # 球门宽
            arc_r = (9.15 / 105.0) * fw          # 罚球弧半径
        else:
            box_d = (6.0 / 40.0) * fw
            box_w = 0.50 * fh
            small_d = box_d * 0.10
            small_w = box_w * 0.55
            spot_d = (6.0 / 40.0) * fw
            goal_w = (3.0 / 20.0) * fh
            arc_r = 0.0

        # 左右大禁区
        for sign in (1, -1):
            if sign > 0:
                box = QRectF(r.left(), cy - box_w / 2, box_d, box_w)
            else:
                box = QRectF(r.right() - box_d, cy - box_w / 2, box_d, box_w)
            p.drawRect(box)

            # 小禁区
            if sign > 0:
                small = QRectF(r.left(), cy - small_w / 2, small_d, small_w)
            else:
                small = QRectF(r.right() - small_d, cy - small_w / 2, small_d, small_w)
            p.drawRect(small)

            # 点球点
            px = r.left() + spot_d if sign > 0 else r.right() - spot_d
            p.setBrush(QColor(255, 255, 255, 135))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(px, cy), line_w * 1.5, line_w * 1.5)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)

            # 罚球弧（仅十一人制，画朝向中圈的那半段）
            if arc_r > 0:
                arc_rect = QRectF(px - arc_r, cy - arc_r, arc_r * 2, arc_r * 2)
                p.drawArc(arc_rect, (-52 * 16) if sign > 0 else (128 * 16), 104 * 16)

            # 球门（画在边线外侧）
            goal_d = max(3.0, (2.0 / 105.0) * fw if self.mode == MODE_11 else (1.2 / 40.0) * fw)
            if sign > 0:
                goal = QRectF(r.left() - goal_d, cy - goal_w / 2, goal_d, goal_w)
            else:
                goal = QRectF(r.right(), cy - goal_w / 2, goal_d, goal_w)
            p.drawRect(goal)

        # 角弧
        arc_r2 = max(4.0, (1.0 / 105.0) * fw * 2.2)
        p.drawArc(QRectF(r.left() - arc_r2, r.top() - arc_r2, arc_r2 * 2, arc_r2 * 2), 270 * 16, 90 * 16)
        p.drawArc(QRectF(r.right() - arc_r2, r.top() - arc_r2, arc_r2 * 2, arc_r2 * 2), 180 * 16, 90 * 16)
        p.drawArc(QRectF(r.left() - arc_r2, r.bottom() - arc_r2, arc_r2 * 2, arc_r2 * 2), 0, 90 * 16)
        p.drawArc(QRectF(r.right() - arc_r2, r.bottom() - arc_r2, arc_r2 * 2, arc_r2 * 2), 90 * 16, 90 * 16)

        p.restore()

    # ---------------- 位置点 ---------------- #
    def _draw_empty_slot(self, p: QPainter, center: QPointF, code: str, layout: Dict) -> None:
        """空位置：虚线圆 + 位置代码，悬停时高亮。"""
        radius = layout["card_w"] * 0.46
        hovered = code == self._hover_slot

        p.save()
        if hovered:
            p.setBrush(QColor(34, 197, 94, 42))
            pen = QPen(QColor(34, 197, 94, 190), 1.8)
        else:
            p.setBrush(QColor(255, 255, 255, 14))
            pen = QPen(QColor(255, 255, 255, 78), 1.3)
        pen.setStyle(Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.drawEllipse(center, radius, radius)

        # 位置代码
        code_font = QFont("Microsoft YaHei UI")
        code_font.setPixelSize(max(9, int(radius * 0.38)))
        code_font.setWeight(QFont.Weight.Bold)
        p.setFont(code_font)
        p.setPen(QColor(255, 255, 255, 210) if hovered else QColor(255, 255, 255, 150))
        p.drawText(QRectF(center.x() - radius, center.y() - radius, radius * 2, radius * 2),
                   Qt.AlignmentFlag.AlignCenter, code)
        p.restore()

    # ---------------- 场上缩略卡 ---------------- #
    def _draw_mini_card(self, p: QPainter, center: QPointF, layout: Dict,
                        player: Player, code: str) -> None:
        """已布置位置的缩略卡：头像 + 姓名 + 号码。"""
        w, h = layout["card_w"], layout["card_h"]
        r = QRectF(center.x() - w / 2, center.y() - h / 2, w, h)
        radius = w * 0.13
        hovered = code == self._hover_slot

        # 投影
        p.setBrush(QColor(0, 0, 0, 110))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(r.translated(0, 2.5), radius, radius)

        # 卡面底
        grad = QLinearGradient(r.topLeft(), r.bottomLeft())
        grad.setColorAt(0.0, QColor("#1d2a39") if not hovered else QColor("#26384c"))
        grad.setColorAt(1.0, QColor("#0f1822") if not hovered else QColor("#17232f"))
        p.setBrush(grad)
        p.drawRoundedRect(r, radius, radius)

        # 头像（占上部 68%）
        av = QRectF(r.left() + 2.5, r.top() + 2.5, w - 5.0, h * 0.68)
        paint_avatar(p, av, radius * 0.75, self.avatar_resolver(player), player.name)

        # 姓名条
        name_font = QFont("Microsoft YaHei UI")
        name_font.setPixelSize(max(8, int(w * 0.145)))
        name_font.setWeight(QFont.Weight.DemiBold)
        p.setFont(name_font)
        p.setPen(QColor("#eef4fb"))
        fm = QFontMetricsF(name_font)
        elided = fm.elidedText(player.name, Qt.TextElideMode.ElideRight, w - 8)
        p.drawText(QRectF(r.left() + 3, av.bottom() + 1, w - 6, h - av.height() - 3),
                   Qt.AlignmentFlag.AlignCenter, elided)

        # 号码徽章（左上角）
        badge_r = max(8.0, w * 0.155)
        bc = QPointF(r.left() + badge_r + 1.5, r.top() + badge_r + 1.5)
        p.setBrush(QColor(10, 16, 23, 235))
        p.setPen(QPen(QColor(255, 255, 255, 60), 1.0))
        p.drawEllipse(bc, badge_r, badge_r)
        p.setPen(QColor("#ffffff"))
        num_font = QFont("Microsoft YaHei UI")
        num_font.setPixelSize(max(7, int(badge_r * 0.95)))
        num_font.setWeight(QFont.Weight.Bold)
        p.setFont(num_font)
        p.drawText(QRectF(bc.x() - badge_r, bc.y() - badge_r, badge_r * 2, badge_r * 2),
                   Qt.AlignmentFlag.AlignCenter, str(player.number))

        # 边框
        p.setBrush(Qt.BrushStyle.NoBrush)
        if hovered:
            p.setPen(QPen(QColor("#f0c674"), 1.8))
        else:
            p.setPen(QPen(QColor(255, 255, 255, 55), 1.0))
        p.drawRoundedRect(r, radius, radius)

    # ------------------------------------------------------------------ #
    # 鼠标交互（点击选人 / 场内拖动）
    # ------------------------------------------------------------------ #
    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            slot = self._slot_at(pos)
            self._press_slot = slot
            self._press_pos = pos.toPoint()
            self._dragging = False
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):  # noqa: N802
        pos = event.position()
        hover = self._slot_at(pos)
        if hover != self._hover_slot:
            self._hover_slot = hover
            self.update()
        self.setCursor(Qt.CursorShape.PointingHandCursor if hover else Qt.CursorShape.ArrowCursor)

        if (self._press_pos is not None and not self._dragging
                and event.buttons() & Qt.MouseButton.LeftButton):
            if (pos.toPoint() - self._press_pos).manhattanLength() >= QApplication.startDragDistance():
                self._begin_slot_drag(pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if (event.button() == Qt.MouseButton.LeftButton
                and self._press_slot is not None and not self._dragging):
            lineup = self.current_lineup()
            if lineup.get(self._press_slot):
                self._open_slot_menu(self._press_slot, event.globalPosition().toPoint())
        self._press_slot = None
        self._press_pos = None
        self._dragging = False
        super().mouseReleaseEvent(event)

    def _begin_slot_drag(self, pos: QPointF) -> None:
        """把场上已有球员拖到另一个位置。"""
        slot = self._press_slot
        lineup = self.current_lineup()
        pid = lineup.get(slot) if slot else None
        if not pid or pid not in self.players:
            return
        player = self.players[pid]
        mime = QMimeData()
        mime.setData(MIME_PLAYER_ID, pid.encode("utf-8"))
        mime.setData(MIME_SLOT, slot.encode("utf-8"))
        mime.setText(player.name)

        drag = QDrag(self)
        drag.setMimeData(mime)
        pm = self.grab()
        pm = pm.scaled(int(pm.width() * 0.35), int(pm.height() * 0.35),
                       Qt.AspectRatioMode.KeepAspectRatio,
                       Qt.TransformationMode.SmoothTransformation)
        drag.setPixmap(pm)
        drag.setHotSpot(QPoint(pm.width() // 2, pm.height() // 2))
        self._dragging = True
        drag.exec(Qt.DropAction.MoveAction)
        self._press_slot = None
        self._press_pos = None
        self._dragging = False

    # ------------------------------------------------------------------ #
    # 拖放
    # ------------------------------------------------------------------ #
    def dragEnterEvent(self, event):  # noqa: N802
        mime = event.mimeData()
        if mime.hasFormat(MIME_PLAYER_ID):
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event):  # noqa: N802
        if event.mimeData().hasFormat(MIME_PLAYER_ID):
            hover = self._slot_at(event.position())
            if hover != self._hover_slot:
                self._hover_slot = hover
                self.update()
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
        else:
            event.ignore()

    def dropEvent(self, event):  # noqa: N802
        mime = event.mimeData()
        if not mime.hasFormat(MIME_PLAYER_ID):
            event.ignore()
            return

        pid = bytes(mime.data(MIME_PLAYER_ID)).decode("utf-8")
        src_slot = None
        if mime.hasFormat(MIME_SLOT):
            src_slot = bytes(mime.data(MIME_SLOT)).decode("utf-8")

        target = self._slot_at(event.position())
        if target is None or pid not in self.players:
            event.ignore()
            return

        lineup = self.current_lineup()

        if src_slot and src_slot in lineup:
            if src_slot == target:
                event.accept()
                return
            # 场上互换 / 移动
            moved = lineup[src_slot]
            occupant = lineup.get(target)
            lineup[target] = moved
            if occupant:
                lineup[src_slot] = occupant
            else:
                del lineup[src_slot]
        else:
            # 从左侧列表拖入：若目标位置有人，则替换下场
            lineup[target] = pid

        self._hover_slot = None
        self.update()
        self.lineup_changed.emit(self.mode, dict(lineup))
        event.setDropAction(Qt.DropAction.MoveAction)
        event.accept()

    # ------------------------------------------------------------------ #
    # 点击位置后的下拉选择菜单
    # ------------------------------------------------------------------ #
    def _open_slot_menu(self, slot: str, global_pos: QPoint) -> None:
        """点击位置点弹出菜单：选人 / 替换 / 移除。"""
        lineup = self.current_lineup()
        label = dict((s[0], s[1]) for s in FORMATION[self.mode]["slots"]).get(slot, slot)
        current = lineup.get(slot)

        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu{background:#151f2b;color:#dbe7f3;border:1px solid #2a3849;padding:6px;min-width:210px;}"
            "QMenu::item{padding:7px 22px 7px 14px;border-radius:6px;}"
            "QMenu::item:selected{background:#243346;}"
            "QMenu::item:disabled{color:#5f7186;}"
            "QMenu::separator{height:1px;background:#2a3849;margin:5px 8px;}"
        )

        header = menu.addAction(f"{slot} · {label}")
        header.setEnabled(False)
        menu.addSeparator()

        if current and current in self.players:
            act_remove = menu.addAction("移除该位置球员")
            act_remove.triggered.connect(lambda: self._clear_slot(slot))
            menu.addSeparator()

        used = set(lineup.values())
        candidates = sorted(
            self.players.values(),
            key=lambda p: (POSITIONS.index(p.position) if p.position in POSITIONS else 99, p.number),
        )
        if not candidates:
            empty = menu.addAction("球员库为空，请先在左侧新增球员")
            empty.setEnabled(False)
            menu.exec(global_pos)
            return

        for player in candidates:
            text = f"{player.number:>2}   {player.name}    · {player.position}"
            if player.id == current:
                text += "   ✓"
            elif player.id in used:
                text += "   (已上场)"
            act = menu.addAction(text)
            act.triggered.connect(
                lambda _checked=False, pid=player.id, s=slot: self._assign(s, pid)
            )

        menu.exec(global_pos)

    def _assign(self, slot: str, pid: str) -> None:
        """把某球员放到指定位置（自动从其他位置摘除，保证一人只占一处）。"""
        lineup = self.current_lineup()
        for other_slot, value in list(lineup.items()):
            if value == pid and other_slot != slot:
                del lineup[other_slot]
        lineup[slot] = pid
        self.update()
        self.lineup_changed.emit(self.mode, dict(lineup))

    def _clear_slot(self, slot: str) -> None:
        lineup = self.current_lineup()
        if lineup.pop(slot, None) is not None:
            self.update()
            self.lineup_changed.emit(self.mode, dict(lineup))

    # ------------------------------------------------------------------ #
    # 尺寸变化
    # ------------------------------------------------------------------ #
    def resizeEvent(self, event):  # noqa: N802
        self._hover_slot = None
        self.update()
        super().resizeEvent(event)
