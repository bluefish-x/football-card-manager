# -*- coding: utf-8 -*-
"""lineup_canvas.py —— 阵容展示画布（竖向球场 / 明亮浅色版）

功能：
1. 绘制竖向俯视足球场（球门在上下两端，长边竖直），十一人制 / 五人制两种比例；
2. 按阵型标注位置点（十一人制 4-3-3，五人制 2-1-1，进攻方向朝上）；
3. 接收从左侧球员列表拖入的卡片（落点自动吸附最近位置）；
4. 点击位置点弹出下拉菜单，直接挑选球员 / 移除 / 替换；
5. 画布随窗口尺寸自动缩放并保持球场真实比例。

对外信号：lineup_changed(mode, lineup) —— 阵容发生变化时发出，由主窗口负责保存。
"""

from __future__ import annotations

import math
from typing import Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import (
    QEasingCurve, QMimeData, QPoint, QPointF, QRectF, Qt, QVariantAnimation, pyqtSignal,
)
from PyQt6.QtGui import (
    QColor, QDrag, QFont, QFontMetricsF, QLinearGradient, QPainter,
    QPainterPath, QPen, QPixmap, QPolygonF, QRadialGradient,
)
from PyQt6.QtWidgets import QApplication, QMenu, QWidget

from data_manager import (
    FORMATIONS, FORMATION_DEFAULT, LEVEL_COLORS, MODE_5, MODE_11, MODE_NAMES, POSITIONS, Player,
)
from player_card import paint_avatar
import theme as T

MIME_PLAYER_ID = "application/x-player-id"
MIME_SLOT = "application/x-slot"

# --------------------------------------------------------------------------- #
# 明亮浅色调色板
# --------------------------------------------------------------------------- #
COL_CANVAS_TOP = T.CANVAS_TOP
COL_CANVAS_BOTTOM = T.CANVAS_BOTTOM
COL_STAGE = T.STAGE
COL_TITLE = T.INK_900
COL_SUBTITLE = T.INK_400
COL_GRASS_TOP = T.GRASS_TOP
COL_GRASS_MID = T.GRASS_MID
COL_GRASS_BOTTOM = T.GRASS_BOTTOM
COL_CARD_BG_TOP = T.CARD_BG_TOP
COL_CARD_BG_BOTTOM = T.CARD_BG_BOTTOM
COL_CARD_BORDER = T.CARD_BORDER
COL_CARD_TEXT = T.INK_800
COL_HOVER = T.GOLD

# --------------------------------------------------------------------------- #
# 阵型定义（各阵型的位置代码 / 中文名 / 归一化坐标）统一维护在 data_manager.py 的
# FORMATIONS 字典中，这里只负责取用，避免两处坐标系不一致。
# --------------------------------------------------------------------------- #


class LineupCanvas(QWidget):
    """阵容画布控件（竖向球场）。

    attributes:
        players          —— {球员 id: Player}
        lineups          —— 两种模式各自的阵容，{"11": {slot: pid}, "5": {...}}
        mode             —— 当前模式 "11" / "5"
        avatar_resolver  —— 回调，把 Player 解析为头像绝对路径（由 DataManager 提供）
    """

    # 3D 相机：俯角越小越"斜"，距离倍数越小透视越猛（两者决定梯形的全部形状）
    PITCH_DEG = 38.0
    PITCH_DIST = 1.6

    lineup_changed = pyqtSignal(str, dict)   # (mode, lineup)
    mode_info = pyqtSignal(str)              # 阵型名称变化时通知
    formation_changed = pyqtSignal(str, str) # (mode, formation) 切换阵型

    def __init__(self, avatar_resolver: Callable[[Player], str], parent: QWidget | None = None):
        super().__init__(parent)
        self.avatar_resolver = avatar_resolver
        self.players: Dict[str, Player] = {}
        #: mode -> 阵型名 -> {位置代码: 球员 id}（直接引用 DataManager 中的字典）
        self.lineups: Dict[str, Dict[str, Dict[str, str]]] = {
            MODE_11: {name: {} for name in FORMATIONS[MODE_11]},
            MODE_5: {name: {} for name in FORMATIONS[MODE_5]},
        }
        #: 每种模式当前阵型
        self.formations: Dict[str, str] = dict(FORMATION_DEFAULT)
        self.mode: str = MODE_11

        self._hover_slot: Optional[str] = None
        self._press_slot: Optional[str] = None
        self._press_pos: Optional[QPoint] = None
        self._dragging = False
        self._press_header = False
        #: 战术板视角：'2d' 俯视 / '3d' 立体斜视
        self.view_mode: str = "2d"
        self._view_btn_rects: Dict[str, QRectF] = {}

        #: 当前 hover 位置的卡片放大进度 0~1（v1.4）
        self._hover_t = 0.0
        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_hover_value)

        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setMinimumSize(560, 520)

    # ------------------------------------------------------------------ #
    # 数据接口
    # ------------------------------------------------------------------ #
    def set_players(self, players: Dict[str, Player]) -> None:
        self.players = dict(players)
        self.update()

    def set_lineup(self, lineups: Dict[str, Dict[str, Dict[str, str]]],
                   mode: str = MODE_11,
                   formations: Dict[str, str] | None = None) -> None:
        """灌入完整阵容数据（mode -> 阵型 -> {slot: pid}）。"""
        merged: Dict[str, Dict[str, Dict[str, str]]] = {}
        for key in (MODE_11, MODE_5):
            given = (lineups or {}).get(key, {}) if isinstance(lineups, dict) else {}
            by_form: Dict[str, Dict[str, str]] = {}
            for name in FORMATIONS[key]:
                slots = given.get(name, {}) if isinstance(given, dict) else {}
                by_form[name] = dict(slots) if isinstance(slots, dict) else {}
            merged[key] = by_form
        self.lineups = merged

        self.formations = dict(FORMATION_DEFAULT)
        if formations:
            for key in (MODE_11, MODE_5):
                name = formations.get(key, "")
                if name in FORMATIONS[key]:
                    self.formations[key] = name

        self.mode = mode if mode in (MODE_11, MODE_5) else MODE_11
        self._hover_slot = None
        self.update()

    def set_mode(self, mode: str) -> None:
        if mode not in (MODE_11, MODE_5) or mode == self.mode:
            return
        self.mode = mode
        self._hover_slot = None
        self._press_slot = None
        self.update()
        self.mode_info.emit(self._spec()["name"])

    def set_formation(self, name: str) -> None:
        """切换当前模式的阵型（同位置代码的球员会保留）。"""
        if name not in FORMATIONS[self.mode] or name == self.formations[self.mode]:
            return
        old = self.current_lineup()
        target = self.lineups[self.mode].setdefault(name, {})
        if not target:
            valid = {s[0] for s in FORMATIONS[self.mode][name]["slots"]}
            target.update({code: pid for code, pid in old.items()
                           if code in valid and pid in self.players})
        self.formations[self.mode] = name
        self._hover_slot = None
        self.update()
        self.formation_changed.emit(self.mode, name)
        self.lineup_changed.emit(self.mode, dict(self.current_lineup()))

    def _on_hover_value(self, value) -> None:
        """场上卡 hover 放大动画帧回调。"""
        self._hover_t = float(value)
        self.update()

    def _animate_hover(self, target: float) -> None:
        """把场上卡的放大进度缓动到 target。"""
        a = self._hover_anim
        a.stop()
        a.setStartValue(float(self._hover_t))
        a.setEndValue(float(target))
        a.setDuration(160 if target >= self._hover_t else 200)
        a.start()

    def _spec(self) -> Dict:
        """当前模式 + 当前阵型的定义。"""
        return FORMATIONS[self.mode][self.formations[self.mode]]

    def current_lineup(self) -> Dict[str, str]:
        return self.lineups[self.mode][self.formations[self.mode]]

    def clear_lineup(self) -> None:
        if not self.current_lineup():
            return
        self.lineups[self.mode][self.formations[self.mode]] = {}
        self.update()
        self.lineup_changed.emit(self.mode, self.current_lineup())

    # ------------------------------------------------------------------ #
    # 布局计算
    # ------------------------------------------------------------------ #
    def _layout(self) -> Dict:
        """计算竖向球场的矩形、卡片尺寸与各位置点的像素坐标。"""
        spec = self._spec()
        margin = 10.0
        header_h = 46.0

        area = QRectF(margin, header_h,
                      max(10.0, self.width() - 2 * margin),
                      max(10.0, self.height() - header_h - margin))

        # 为球门、白色展台与卡片半高留出边距
        inner = area.adjusted(30, 26, -30, -26)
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

        # 卡片尺寸按球场宽度推算；阵型坐标本身存在同排错位（如 LW 与 ST 的 y 差），
        # 用"最近行距"去压卡宽会误伤整张球场，故这里不做纵向压缩，只按宽度推算。
        card_w = max(58.0, min(92.0, fw * 0.19))
        card_h = card_w * 1.28

        points: Dict[str, QPointF] = {}
        scales: Dict[str, float] = {}
        quad = None
        if self.view_mode == "3d":
            # 立体视角：整块可用区域交给透视适配。透视后的球场接近方形，
            # 若仍按竖版 field 收窄，会浪费横向空间，卡片也会被挤成一团。
            area3 = area.adjusted(6, 10, -6, -14)
            quad = self._persp_quad(area3)
            xs = [q.x() for q in quad]
            ys = [q.y() for q in quad]
            field = QRectF(min(xs), min(ys),
                           max(xs) - min(xs), max(ys) - min(ys))
            card_w = max(66.0, min(106.0, field.width() * 0.20)) * 0.98
            card_h = card_w * 1.28
            for code, _label, x, y in spec["slots"]:
                stand = self._bilinear(quad, x, y)
                sc = self._depth_scale(y)     # 真实 1/z 缩放，近端 1.0
                scales[code] = sc
                # 卡片"站"在草皮上：以站立点为卡底中心
                points[code] = QPointF(stand.x(), stand.y() - card_h * sc / 2.0)
        else:
            for code, _label, x, y in spec["slots"]:
                points[code] = QPointF(field.left() + x * fw, field.top() + y * fh)
                scales[code] = 1.0
        return {"field": field, "card_w": card_w, "card_h": card_h,
                "points": points, "area": area, "quad": quad, "scales": scales}

    def _slot_at(self, pos: QPointF) -> Optional[str]:
        """命中测试：用卡片的实际矩形（外扩 3px 抗抖动）。

        早期版本用"到卡中心距离 <= 1.15 * card_w"的圆形判定，半径比卡本身大一圈，
        鼠标明明停在空白处也会命中附近的卡，于是 hover 反光"卡"在一张卡上不走。
        """
        layout = self._layout()
        w, h = layout["card_w"], layout["card_h"]
        pad = 3.0
        for code, pt in layout["points"].items():
            sc = layout["scales"].get(code, 1.0)
            if (abs(pos.x() - pt.x()) <= w * sc / 2 + pad
                    and abs(pos.y() - pt.y()) <= h * sc / 2 + pad):
                return code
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
        if self.view_mode == "3d":
            self._draw_pitch_3d(p, layout)
        else:
            self._draw_stage(p, layout["field"])
            self._draw_pitch(p, layout["field"], layout)

        lineup = self.current_lineup()
        slots = list(self._spec()["slots"])
        if self.view_mode == "3d":
            # 立体视角：先画远处的卡，近处的盖在上面
            slots.sort(key=lambda item: layout["points"][item[0]].y())

        for code, _label, _x, _y in slots:
            if code not in lineup or lineup.get(code) not in self.players:
                self._draw_empty_slot(p, layout["points"][code], code, layout)

        for code, _label, _x, _y in slots:
            pid = lineup.get(code)
            player = self.players.get(pid) if pid else None
            if player is None:
                continue
            self._draw_mini_card(p, layout["points"][code], layout, player, code)

    def _draw_background(self, p: QPainter) -> None:
        """浅色画布底：柔和竖向渐变 + 中央柔光。"""
        bg = QLinearGradient(0, 0, 0, self.height())
        bg.setColorAt(0.0, QColor(COL_CANVAS_TOP))
        bg.setColorAt(1.0, QColor(COL_CANVAS_BOTTOM))
        p.fillRect(self.rect(), bg)

        glow = QRadialGradient(QPointF(self.width() / 2, self.height() / 2),
                               max(self.width(), self.height()) * 0.62)
        glow.setColorAt(0.0, QColor(255, 255, 255, 150))
        glow.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillRect(self.rect(), glow)

    def _draw_header(self, p: QPainter, layout: Dict) -> None:
        """顶部标题：阵型名称（可点击切换）+ 模式 + 上场人数。"""
        spec = self._spec()
        # 阵型名（4-3-3 / 2-1-1）用窄体比分字体，一眼可读
        title_font = T.display_font(T.FONT_LG + 1, QFont.Weight.Bold, spacing=0.8)
        p.setFont(title_font)
        p.setPen(QColor(COL_TITLE))
        fm = QFontMetricsF(title_font)
        p.drawText(QRectF(20, 12, fm.horizontalAdvance(spec["name"]) + 4, 26),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   spec["name"])

        # 阵型下拉三角（提示可点击切换）
        arrow_x = 20 + fm.horizontalAdvance(spec["name"]) + 10
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(COL_SUBTITLE))
        p.drawPolygon(QPolygonF([QPointF(arrow_x, 20), QPointF(arrow_x + 9, 20),
                                 QPointF(arrow_x + 4.5, 26)]))

        sub_font = QFont(T.FONT_FAMILY)
        sub_font.setPixelSize(T.FONT_SM)
        p.setFont(sub_font)
        p.setPen(QColor(COL_SUBTITLE))
        p.drawText(QRectF(arrow_x + 16, 12, 280, 26),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   f"{MODE_NAMES[self.mode]} · 点击可切换阵型")

        # 视角切换：俯视 / 立体
        pill_w, pill_h, pill_gap = 62.0, 26.0, 6.0
        right = self.width() - 18.0
        r3 = QRectF(right - pill_w, 10.0, pill_w, pill_h)
        r2 = QRectF(r3.left() - pill_gap - pill_w, 10.0, pill_w, pill_h)
        self._view_btn_rects = {"2d": r2, "3d": r3}
        pill_font = QFont(T.FONT_FAMILY)
        pill_font.setPixelSize(T.FONT_SM)
        for key, rect, label in (("2d", r2, "俯视"), ("3d", r3, "立体")):
            active = self.view_mode == key
            if active:
                p.setBrush(QColor(34, 48, 61))
                p.setPen(Qt.PenStyle.NoPen)
            else:
                p.setBrush(QColor(255, 255, 255, 235))
                p.setPen(QPen(QColor(T.LINE_200), 1.0))
            p.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
            p.setFont(pill_font)
            p.setPen(QColor("#ffffff") if active else QColor(COL_SUBTITLE))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)

        lineup = self.current_lineup()
        filled = sum(1 for pid in lineup.values() if pid in self.players)
        total = len(spec["slots"])
        if self.width() >= 820:
            text = f"已上场 {filled}/{total}  ·  拖拽球员卡到位置，或点击位置选择球员"
        else:
            text = f"已上场 {filled}/{total}"
        p.setPen(QColor(COL_SUBTITLE))
        p.setFont(sub_font)
        p.drawText(QRectF(140, 12, max(120.0, r2.left() - 152), 26),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, text)

    # ---------------- 立体视角（透视投影） ---------------- #
    @staticmethod
    def _bilinear(quad, u: float, v: float) -> QPointF:
        """把球场单位坐标 (u, v) 按梯形四角做双线性插值 → 画布坐标。

        u=0/1 是左右边线，v=0/1 是远端/近端底线。四角顺序 (上左, 上右, 下右, 下左)。
        """
        tl, tr, br, bl = quad
        x = (tl.x() * (1 - u) * (1 - v) + tr.x() * u * (1 - v)
             + br.x() * u * v + bl.x() * (1 - u) * v)
        y = (tl.y() * (1 - u) * (1 - v) + tr.y() * u * (1 - v)
             + br.y() * u * v + bl.y() * (1 - u) * v)
        return QPointF(x, y)

    def _persp_project(self, u: float, v: float):
        """把球场单位坐标 (u, v) 用真实相机模型投影成归一化屏幕坐标。

        世界：球场 68×105，v=0 为远端（y=+52.5），相机位于近端之外上方，
        俯角 PITCH_DEG 看向球场中心。透视收敛由 1/z 自然给出——梯形的收窄、
        条纹的疏密、卡片的近大远小都来自同一组参数，所以不会出现
        "宽度缩了但长度没缩"这种不协调。
        """
        th = math.radians(self.PITCH_DEG)
        # 世界尺寸随模式切换，相机距离按球场长度成比例，梯形形状才一致
        l_w, l_h = (20.0, 40.0) if self.mode == MODE_5 else (68.0, 105.0)
        dist = self.PITCH_DIST * l_h
        x = (u - 0.5) * l_w
        y = (0.5 - v) * l_h
        z = y * math.cos(th) + dist
        return x / z, -(y * math.sin(th)) / z

    def _depth_scale(self, v: float) -> float:
        """卡片在纵深 v 处的缩放：以近端为 1.0，远端按 1/z 自然收小。"""
        th = math.radians(self.PITCH_DEG)
        l_h = 40.0 if self.mode == MODE_5 else 105.0
        dist = self.PITCH_DIST * l_h
        z = (0.5 - v) * l_h * math.cos(th) + dist
        z_near = -0.5 * l_h * math.cos(th) + dist
        return z_near / z

    def _persp_quad(self, field: QRectF):
        """投影四个角并按画布等比适配，返回梯形四角（左上、右上、右下、左下）。"""
        corners = [self._persp_project(0.0, 0.0), self._persp_project(1.0, 0.0),
                   self._persp_project(1.0, 1.0), self._persp_project(0.0, 1.0)]
        xs = [c[0] for c in corners]
        ys = [c[1] for c in corners]
        span_x = max(xs) - min(xs)
        span_y = max(ys) - min(ys)
        scale = min(field.width() * 0.94 / span_x, field.height() * 0.84 / span_y)
        ox = field.center().x() - (min(xs) + max(xs)) / 2.0 * scale
        oy = field.center().y() - (min(ys) + max(ys)) / 2.0 * scale - field.height() * 0.02
        self._proj = {"scale": scale, "ox": ox, "oy": oy}
        return [QPointF(ox + x * scale, oy + y * scale) for x, y in corners]

    def _p3(self, u: float, v: float) -> QPointF:
        """球场单位坐标 → 屏幕坐标（精确透视，非线性插值）。"""
        pr = getattr(self, "_proj", None)
        if not pr:
            return QPointF(0.0, 0.0)
        sx, sy = self._persp_project(u, v)
        return QPointF(pr["ox"] + sx * pr["scale"], pr["oy"] + sy * pr["scale"])

    @staticmethod
    def _poly_path(points) -> QPainterPath:
        path = QPainterPath()
        path.moveTo(points[0])
        for pt in points[1:]:
            path.lineTo(pt)
        path.closeSubpath()
        return path

    def set_view_mode(self, mode: str) -> None:
        """切换战术板视角：'2d' 俯视 / '3d' 立体斜视。"""
        if mode not in ("2d", "3d") or mode == self.view_mode:
            return
        self.view_mode = mode
        self._hover_slot = None
        self._hover_t = 0.0
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.update()

    def _draw_pitch_3d(self, p: QPainter, layout: Dict) -> None:
        """立体战术板：梯形草皮 + 透视白线 + 场馆底板与厚度。"""
        quad = layout["quad"]
        if not quad:
            return
        w = layout["card_w"]

        p.save()
        # ---------- 底板（白色展台）----------
        pad = 18.0
        stage = [QPointF(quad[0].x() - pad, quad[0].y() - pad),
                 QPointF(quad[1].x() + pad, quad[1].y() - pad),
                 QPointF(quad[2].x() + pad, quad[2].y() + pad),
                 QPointF(quad[3].x() - pad, quad[3].y() + pad)]
        # 柔和投影：三层渐层下移
        for off, alpha in ((14.0, 26), (9.0, 40), (4.0, 58)):
            p.setBrush(QColor(24, 44, 70, alpha))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawPolygon(QPolygonF([QPointF(pt.x(), pt.y() + off) for pt in stage]))
        # 展台厚度：侧面做横向渐变（左暗 → 中间受光 → 右侧回落），才有"块"的体积
        side = [QPointF(pt.x(), pt.y() + 14.0) for pt in stage]
        side_grad = QLinearGradient(QPointF(stage[3].x(), 0.0),
                                    QPointF(stage[2].x(), 0.0))
        side_grad.setColorAt(0.0, QColor(186, 202, 220))
        side_grad.setColorAt(0.42, QColor(231, 240, 249))
        side_grad.setColorAt(1.0, QColor(193, 209, 224))
        p.setBrush(side_grad)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon(QPolygonF(side))
        # 底沿压一道暗边，把台子的下缘"切"出来
        p.setPen(QPen(QColor(150, 168, 188, 210), 3.0))
        p.drawLine(QPointF(side[3].x(), side[3].y() - 1.0),
                   QPointF(side[2].x(), side[2].y() - 1.0))
        # 展台面
        p.setBrush(QColor(COL_STAGE))
        p.drawPolygon(QPolygonF(stage))

        # ---------- 草皮 ----------
        path = self._poly_path(quad)
        grass = QLinearGradient(quad[0], quad[3])
        grass.setColorAt(0.0, QColor(COL_GRASS_TOP))
        grass.setColorAt(0.5, QColor(COL_GRASS_MID))
        grass.setColorAt(1.0, QColor(COL_GRASS_BOTTOM))
        p.setBrush(grass)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPath(path)

        # 草皮条纹：按 v 分 10 段，每段是一个梯形条带（近处自然更厚）
        stripes = 10
        p.setBrush(QColor(255, 255, 255, 40))
        for i in range(0, stripes, 2):
            v0, v1 = i / stripes, (i + 1) / stripes
            band = [self._p3(0.0, v0), self._p3(1.0, v0),
                    self._p3(1.0, v1), self._p3(0.0, v1)]
            p.drawPolygon(QPolygonF(band))

        # 远端空气雾 + 近端地面暗影，做出纵深
        fog = QLinearGradient(quad[0], self._p3(0.5, 0.35))
        fog.setColorAt(0.0, QColor(255, 255, 255, 42))
        fog.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setBrush(fog)
        p.drawPath(self._poly_path([quad[0], quad[1], self._p3(1.0, 0.35),
                                    self._p3(0.0, 0.35)]))
        near = QLinearGradient(self._p3(0.5, 0.80), quad[3])
        near.setColorAt(0.0, QColor(16, 54, 28, 0))
        near.setColorAt(1.0, QColor(16, 54, 28, 46))
        p.setBrush(near)
        p.drawPath(self._poly_path([self._p3(0.0, 0.80),
                                    self._p3(1.0, 0.80), quad[2], quad[3]]))

        # ---------- 白线 ----------
        line_w = max(1.2, w * 0.022)
        pen = QPen(QColor(255, 255, 255, 240))
        pen.setWidthF(line_w)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)                                        # 边线
        p.drawLine(self._p3(0, 0.5), self._p3(1, 0.5))   # 中线

        fw, fh = layout["field"].width(), layout["field"].height()
        if self.mode == MODE_11:
            circle_r = (9.15 / 68.0) * fw
            box_w = (40.32 / 68.0) * fw
            box_h = (16.5 / 105.0) * fh
            small_w = (18.32 / 68.0) * fw
            small_h = (5.5 / 105.0) * fh
            spot_h = (11.0 / 105.0) * fh
        else:
            circle_r = (3.0 / 20.0) * fw
            box_w, box_h = 0.50 * fw, (6.0 / 40.0) * fh
            small_w, small_h = box_w * 0.55, box_h * 0.10
            spot_h = (6.0 / 40.0) * fh

        # 中圈：沿圆周逐点投影成多边形——透视压缩由 1/z 决定，不用椭圆近似
        if self.mode == MODE_11:
            ru, rv = 9.15 / 68.0, 9.15 / 105.0
        else:
            ru, rv = 3.0 / 20.0, 3.0 / 40.0
        ring = [self._p3(0.5 + ru * math.cos(2 * math.pi * k / 64),
                         0.5 + rv * math.sin(2 * math.pi * k / 64)) for k in range(64)]
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolygon(QPolygonF(ring))
        c = self._p3(0.5, 0.5)
        p.setBrush(QColor(255, 255, 255, 240))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(c, line_w * 1.8, line_w * 1.8)

        # 远端球门：门线外一点点立起一个框 + 淡网格，让"立体"有纵深参照
        goal_w = (7.32 / 68.0) * fw if self.mode == MODE_11 else (3.0 / 20.0) * fw
        goal_h = max(11.0, w * 0.19)
        gu0, gu1 = 0.5 - goal_w / fw / 2, 0.5 + goal_w / fw / 2
        g0 = self._p3(gu0, 0.0)
        g1 = self._p3(gu1, 0.0)
        p.setPen(QPen(QColor(196, 212, 226, 240), line_w * 0.9))
        p.drawPolygon(QPolygonF([g0, g1,
                                 QPointF(g1.x(), g1.y() - goal_h),
                                 QPointF(g0.x(), g0.y() - goal_h)]))
        p.setPen(QPen(QColor(196, 212, 226, 150), 1.0))
        for i in range(1, 6):
            t = i / 6
            x = g0.x() + (g1.x() - g0.x()) * t
            p.drawLine(QPointF(x, g0.y()), QPointF(x, g0.y() - goal_h))
        for i in (1, 2):
            y = g0.y() - goal_h * i / 3
            p.drawLine(QPointF(g0.x(), y), QPointF(g1.x(), y))

        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for near_end in (False, True):
            if near_end:
                v_box, v_small, v_spot = 1 - box_h / fh, 1 - small_h / fh, 1 - spot_h / fh
            else:
                v_box, v_small, v_spot = box_h / fh, small_h / fh, spot_h / fh
            u0, u1 = 0.5 - box_w / fw / 2, 0.5 + box_w / fw / 2
            su0, su1 = 0.5 - small_w / fw / 2, 0.5 + small_w / fw / 2
            v_edge = 1.0 if near_end else 0.0
            box = [self._p3(u0, v_edge), self._p3(u1, v_edge),
                   self._p3(u1, v_box), self._p3(u0, v_box)]
            small = [self._p3(su0, v_edge), self._p3(su1, v_edge),
                     self._p3(su1, v_small), self._p3(su0, v_small)]
            p.drawPolygon(QPolygonF(box))
            p.drawPolygon(QPolygonF(small))
            spot = self._p3(0.5, v_spot)
            p.setBrush(QColor(255, 255, 255, 240))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(spot, line_w * 1.6, line_w * 1.6)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)

        p.restore()

    # ---------------- 白色展台 ---------------- #
    def _draw_stage(self, p: QPainter, field: QRectF) -> None:
        """球场外围的白色圆角展台（含柔和投影），让竖向球场不显空。"""
        pad = 16.0
        stage = field.adjusted(-pad, -pad, pad, pad)

        T.paint_contact_shadow(p, stage, 18, depth=9.0, alpha=76)

        p.setBrush(QColor(COL_STAGE))
        p.drawRoundedRect(stage, 18, 18)

        # 展台顶部反光 + 内缘高光，像一块磨砂亚克力底板
        stage_grad = QLinearGradient(stage.topLeft(), stage.bottomLeft())
        stage_grad.setColorAt(0.0, QColor(247, 251, 255, 235))
        stage_grad.setColorAt(0.18, QColor(255, 255, 255, 0))
        p.setBrush(stage_grad)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(stage, 18, 18)
        T.paint_rim(p, stage, 18, outer=T.LINE_200, outer_alpha=150, inner_alpha=225)

        # 展台四角淡淡的装饰线
        p.setPen(QPen(QColor(210, 224, 238, 190), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(stage, 18, 18)

    # ---------------- 球场（竖向） ---------------- #
    def _draw_pitch(self, p: QPainter, r: QRectF, layout: Dict) -> None:
        fw, fh = r.width(), r.height()
        cx, cy = r.center().x(), r.center().y()

        p.save()
        clip = QPainterPath()
        clip.addRect(r)
        p.setClipPath(clip)

        # 草地渐变（浅亮绿）
        grass = QLinearGradient(r.topLeft(), r.bottomLeft())
        grass.setColorAt(0.0, QColor(COL_GRASS_TOP))
        grass.setColorAt(0.5, QColor(COL_GRASS_MID))
        grass.setColorAt(1.0, QColor(COL_GRASS_BOTTOM))
        p.setBrush(grass)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRect(r)

        # 横向草坪条纹（竖版球场沿长度方向分条）
        stripes = 10
        sh = fh / stripes
        p.setBrush(QColor(255, 255, 255, 36))
        for i in range(0, stripes, 2):
            p.drawRect(QRectF(r.left(), r.top() + i * sh, fw, sh))

        # 顶部光照：让草皮有"打过灯"的湿润感
        sheen = QLinearGradient(r.topLeft(), r.bottomLeft())
        sheen.setColorAt(0.0, QColor(255, 255, 255, 86))
        sheen.setColorAt(0.35, QColor(255, 255, 255, 26))
        sheen.setColorAt(0.65, QColor(255, 255, 255, 0))
        p.setBrush(sheen)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRect(r)

        # 中心柔光斑
        glow = QRadialGradient(QPointF(cx, r.top() + fh * 0.30), fw * 1.05)
        glow.setColorAt(0.0, QColor(255, 255, 255, 62))
        glow.setColorAt(0.55, QColor(255, 255, 255, 18))
        glow.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setBrush(glow)
        p.drawRect(r)

        # 上下两端的内阴影，做出草坪的凹陷深度
        for top_edge in (True, False):
            shade = QLinearGradient(
                r.left(), r.top() if top_edge else r.bottom(),
                r.left(), r.top() + fh * 0.10 if top_edge else r.bottom() - fh * 0.10,
            )
            shade.setColorAt(0.0, QColor(18, 60, 32, 52))
            shade.setColorAt(1.0, QColor(18, 60, 32, 0))
            p.setBrush(shade)
            p.drawRect(QRectF(r.left(), r.top(), fw, fh * 0.10) if top_edge
                       else QRectF(r.left(), r.bottom() - fh * 0.10, fw, fh * 0.10))

        # 线条
        line_w = max(1.2, fw / 430.0 * 1.6)
        pen = QPen(QColor(255, 255, 255, 240))
        pen.setWidthF(line_w)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

        p.drawRect(r)                                        # 边线
        p.drawLine(QPointF(r.left(), cy), QPointF(r.right(), cy))   # 中线（横向）

        if self.mode == MODE_11:
            circle_r = (9.15 / 68.0) * fw
            box_w = (40.32 / 68.0) * fw
            box_h = (16.5 / 105.0) * fh
            small_w = (18.32 / 68.0) * fw
            small_h = (5.5 / 105.0) * fh
            spot_h = (11.0 / 105.0) * fh
            goal_w = (7.32 / 68.0) * fw
            goal_d = max(4.0, (2.0 / 105.0) * fh)
            arc_r = (9.15 / 105.0) * fh
        else:
            circle_r = (3.0 / 20.0) * fw
            box_w = 0.50 * fw
            box_h = (6.0 / 40.0) * fh
            small_w = box_w * 0.55
            small_h = box_h * 0.10
            spot_h = (6.0 / 40.0) * fh
            goal_w = (3.0 / 20.0) * fw
            goal_d = max(3.0, (1.2 / 40.0) * fh)
            arc_r = 0.0

        # 中圈 + 中点
        p.drawEllipse(QPointF(cx, cy), circle_r, circle_r)
        p.setBrush(QColor(255, 255, 255, 240))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy), line_w * 1.8, line_w * 1.8)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

        # 上下两端对称绘制禁区、球门区、点球点、罚球弧、球门
        for sign in (1, -1):   # +1 表示上端（对方），-1 表示下端（我方）
            if sign > 0:
                box = QRectF(cx - box_w / 2, r.top(), box_w, box_h)
                small = QRectF(cx - small_w / 2, r.top(), small_w, small_h)
                spot = QPointF(cx, r.top() + spot_h)
                goal = QRectF(cx - goal_w / 2, r.top() - goal_d, goal_w, goal_d)
                arc_start, arc_span = 40 * 16, 100 * 16
            else:
                box = QRectF(cx - box_w / 2, r.bottom() - box_h, box_w, box_h)
                small = QRectF(cx - small_w / 2, r.bottom() - small_h, small_w, small_h)
                spot = QPointF(cx, r.bottom() - spot_h)
                goal = QRectF(cx - goal_w / 2, r.bottom(), goal_w, goal_d)
                arc_start, arc_span = 220 * 16, 100 * 16

            p.drawRect(box)
            p.drawRect(small)

            p.setBrush(QColor(255, 255, 255, 240))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(spot, line_w * 1.6, line_w * 1.6)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)

            if arc_r > 0:
                p.drawArc(QRectF(spot.x() - arc_r, spot.y() - arc_r, arc_r * 2, arc_r * 2),
                          arc_start, arc_span)

            p.drawRect(goal)

        # 角弧
        arc_r2 = max(5.0, (1.0 / 105.0) * fh * 2.2)
        p.drawArc(QRectF(r.left() - arc_r2, r.top() - arc_r2, arc_r2 * 2, arc_r2 * 2), 270 * 16, 90 * 16)
        p.drawArc(QRectF(r.right() - arc_r2, r.top() - arc_r2, arc_r2 * 2, arc_r2 * 2), 180 * 16, 90 * 16)
        p.drawArc(QRectF(r.left() - arc_r2, r.bottom() - arc_r2, arc_r2 * 2, arc_r2 * 2), 0, 90 * 16)
        p.drawArc(QRectF(r.right() - arc_r2, r.bottom() - arc_r2, arc_r2 * 2, arc_r2 * 2), 90 * 16, 90 * 16)

        p.restore()

    # ---------------- 空位置 ---------------- #
    def _draw_empty_slot(self, p: QPainter, center: QPointF, code: str, layout: Dict) -> None:
        radius = layout["card_w"] * 0.46 * layout["scales"].get(code, 1.0)
        hovered = code == self._hover_slot

        p.save()
        if hovered:
            p.setBrush(QColor(255, 214, 102, 130))
            pen = QPen(QColor(255, 255, 255, 245), 2.2)
        else:
            p.setBrush(QColor(255, 255, 255, 64))
            pen = QPen(QColor(255, 255, 255, 215), 1.5)
        pen.setStyle(Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.drawEllipse(center, radius, radius)

        code_font = T.display_font(max(9, int(radius * 0.38)), QFont.Weight.Bold, spacing=0.5)
        p.setFont(code_font)

        # 白字 + 淡投影，保证草绿色底上清晰
        p.setPen(QColor(20, 60, 40, 120))
        p.drawText(QRectF(center.x() - radius, center.y() - radius + 1.5,
                          radius * 2, radius * 2), Qt.AlignmentFlag.AlignCenter, code)
        p.setPen(QColor(255, 255, 255, 250))
        p.drawText(QRectF(center.x() - radius, center.y() - radius, radius * 2, radius * 2),
                   Qt.AlignmentFlag.AlignCenter, code)
        p.restore()

    # ---------------- 场上缩略卡（明亮白卡） ---------------- #
    def _draw_mini_card(self, p: QPainter, center: QPointF, layout: Dict,
                        player: Player, code: str) -> None:
        w, h = layout["card_w"], layout["card_h"]
        r = QRectF(center.x() - w / 2, center.y() - h / 2, w, h)
        radius = w * 0.13
        hovered = code == self._hover_slot
        # 关键：只有真正被悬停的那一张卡走反光/放大，其余卡必须静止
        t = self._hover_t if hovered else 0.0
        # 立体视角：卡片按纵深缩放（近大远小）
        depth = layout["scales"].get(code, 1.0)
        if abs(depth - 1.0) > 0.001:
            p.save()
            p.translate(center)
            p.scale(depth, depth)
            p.translate(-center)
        # 综合评分（六项平均）决定这张场上小卡的颜色；S 级另走专属材质
        rating = player.rating_level()
        rating_c = QColor(LEVEL_COLORS[rating])
        is_s = T.is_s(rating)

        if abs(depth - 1.0) > 0.001:
            # 立体视角：卡片是立在草皮上的一块板子，投影分三层叠加——
            # 扩散层（宽而淡）→ 主体层 → 接触层（窄而实），越贴地越深，
            # 光从上方来，所以投影整体向近端偏一点。
            gy = center.y() + h / 2.0
            # 落地投影：三层同心椭圆全用径向羽化（没有硬边），
            # 越小的那层越深、越贴住卡底——这是"重量感"的来源
            for ew_k, eh_k, peak, drop in ((1.52, 0.42, 70, 0.105),
                                           (1.12, 0.24, 104, 0.052),
                                           (0.86, 0.13, 138, 0.014)):
                ew, eh = w * ew_k, w * eh_k
                cy = gy + w * drop
                grad = QRadialGradient(QPointF(center.x(), cy), ew / 2.0)
                grad.setColorAt(0.0, QColor(18, 44, 30, peak))
                grad.setColorAt(0.46, QColor(18, 44, 30, int(peak * 0.72)))
                grad.setColorAt(0.76, QColor(18, 44, 30, int(peak * 0.26)))
                grad.setColorAt(1.0, QColor(18, 44, 30, 0))
                p.save()
                p.setBrush(grad)
                p.setPen(Qt.PenStyle.NoPen)
                p.translate(center.x(), cy)
                p.scale(1.0, (eh / ew) * 2.0)
                p.translate(-center.x(), -cy)
                p.drawEllipse(QRectF(center.x() - ew / 2.0, cy - ew / 2.0, ew, ew))
                p.restore()
            # 卡片自身的厚度面：向下偏移一点点，露出一条实体边，才不像纸片
            thick = max(2.0, h * 0.020)
            th_grad = QLinearGradient(QPointF(r.left(), 0), QPointF(r.right(), 0))
            if is_s:
                th_grad.setColorAt(0.0, QColor(46, 10, 14, 225))
                th_grad.setColorAt(0.55, QColor(92, 22, 26, 200))
                th_grad.setColorAt(1.0, QColor(54, 12, 16, 220))
            else:
                th_grad.setColorAt(0.0, QColor(156, 172, 190, 178))
                th_grad.setColorAt(0.55, QColor(212, 224, 235, 160))
                th_grad.setColorAt(1.0, QColor(168, 184, 200, 172))
            p.setBrush(th_grad)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(r.left(), r.top() + thick, w, h), radius, radius)
        else:
            # 柔和投影（不随卡片缩放，留在地面上 —— 卡片放大才有被拎起来的错觉）
            T.paint_contact_shadow(p, r, radius, depth=6.0 + t * 5.0,
                                   alpha=int(86 + t * 30))

        if t > 0.002:
            p.save()
            scale = 1.0 + 0.04 * t
            p.translate(center)
            p.scale(scale, scale)
            p.translate(-center)

        # 卡底：常规卡白底染评级色；S 卡走深红专属卡背（顶部受光、底部沉黑）
        if is_s:
            grad = T.s_card_gradient(r)
        else:
            grad = QLinearGradient(r.topLeft(), r.bottomLeft())
            grad.setColorAt(0.0, QColor(COL_CARD_BG_TOP))
            grad.setColorAt(1.0, QColor(T.mix(COL_CARD_BG_BOTTOM, rating_c.name(), 0.18)))
        p.setBrush(grad)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(r, radius, radius)

        if is_s:
            T.paint_diagonal_texture(p, r, radius, alpha=12, step=6.0, color="#ffffff")
            T.paint_s_vignette(p, r, radius, strength=96)

        # 斜向反光：基础 0.20，hover 时提到 0.46，并叠加一道从左扫到右的镜面亮带
        T.paint_gloss(p, r, radius, strength=0.20 + 0.12 * t,
                      height_ratio=0.40, direction="diagonal")

        # 顶部评级色缎带 + 同色向下辉光
        ribbon = max(2.6, h * 0.034)
        p.save()
        clip = QPainterPath()
        clip.addRoundedRect(r, radius, radius)
        p.setClipPath(clip)
        ribbon_c = QColor(T.S_GOLD) if is_s else rating_c
        p.setBrush(ribbon_c)
        p.drawRect(QRectF(r.left(), r.top(), w, ribbon))
        rb = QLinearGradient(r.left(), r.top(), r.left(), r.top() + ribbon * 3.4)
        rb0 = QColor(ribbon_c)
        rb0.setAlphaF(0.26)
        rb1 = QColor(rating_c)
        rb1.setAlphaF(0.0)
        rb.setColorAt(0.0, rb0)
        rb.setColorAt(1.0, rb1)
        p.setBrush(rb)
        p.drawRect(QRectF(r.left(), r.top(), w, ribbon * 3.4))
        p.restore()

        # 头像（上部，让出顶部缎带）
        av = QRectF(r.left() + 2.5, r.top() + 2.5 + ribbon, w - 5.0, h * 0.585)
        paint_avatar(p, av, radius * 0.72, self.avatar_resolver(player), player.name, dark=is_s)
        # 头像玻璃反光
        p.save()
        av_clip = QPainterPath()
        av_clip.addRoundedRect(av, radius * 0.72, radius * 0.72)
        p.setClipPath(av_clip)
        T.paint_gloss(p, av, radius * 0.72, strength=0.22, height_ratio=0.36)
        p.restore()

        if is_s:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(T.S_GOLD), 1.1))
            p.drawRoundedRect(av, radius * 0.72, radius * 0.72)

        # 姓名
        name_font = QFont(T.FONT_FAMILY)
        name_font.setPixelSize(max(8, min(12, int(h * 0.128))))
        name_font.setWeight(QFont.Weight.DemiBold)
        p.setFont(name_font)
        p.setPen(QColor(T.S_INK if is_s else COL_CARD_TEXT))
        fm = QFontMetricsF(name_font)
        elided = fm.elidedText(player.name, Qt.TextElideMode.ElideRight, w - 8)
        p.save()
        p.setClipPath(clip)     # 文字严格裁在卡片内
        p.drawText(QRectF(r.left() + 3, av.bottom() + 1, w - 6, r.bottom() - av.bottom() - 2),
                   Qt.AlignmentFlag.AlignCenter, elided)
        p.restore()

        # 号码徽章（左上角，评级色 + 高光）
        badge_r = max(8.0, w * 0.155)
        bc = QPointF(r.left() + badge_r + 1.5, r.top() + badge_r + 1.5)
        if is_s:
            metal = QLinearGradient(QPointF(bc.x() - badge_r, bc.y() - badge_r),
                                    QPointF(bc.x() + badge_r, bc.y() + badge_r))
            metal.setColorAt(0.0, QColor(T.S_GOLD_LIGHT))
            metal.setColorAt(0.52, QColor(T.S_GOLD))
            metal.setColorAt(1.0, QColor(T.S_GOLD_DEEP))
            p.setBrush(metal)
            p.setPen(QPen(QColor(T.S_GOLD_LIGHT), 1.0))
        else:
            p.setBrush(rating_c)
            p.setPen(QPen(QColor(255, 255, 255, 215), 1.1))
        p.drawEllipse(bc, badge_r, badge_r)
        p.save()
        bclip = QPainterPath()
        bclip.addEllipse(bc, badge_r - 1, badge_r - 1)
        p.setClipPath(bclip)
        T.paint_gloss(p, QRectF(bc.x() - badge_r, bc.y() - badge_r, badge_r * 2, badge_r * 2),
                      badge_r, strength=0.44, height_ratio=0.5)
        p.restore()
        p.setPen(QColor("#4a1013") if is_s else T.ink_on(rating_c.name()))
        num_font = T.display_font(max(8, int(badge_r * 1.05)), QFont.Weight.Bold, spacing=0.2)
        p.setFont(num_font)
        p.drawText(QRectF(bc.x() - badge_r, bc.y() - badge_r, badge_r * 2, badge_r * 2),
                   Qt.AlignmentFlag.AlignCenter, str(player.number))

        # 立体视角：卡底内侧压一层环境遮蔽，与脚下的投影连成一体
        if abs(depth - 1.0) > 0.001:
            p.save()
            p.setClipPath(clip)
            ao = QLinearGradient(QPointF(0, r.bottom() - h * 0.26),
                                 QPointF(0, r.bottom()))
            ao.setColorAt(0.0, QColor(16, 30, 24, 0))
            ao.setColorAt(1.0, QColor(16, 30, 24, 58))
            p.setBrush(ao)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRect(QRectF(r.left(), r.bottom() - h * 0.26, w, h * 0.26))
            p.restore()

        # 边框：默认即带评级色
        p.setBrush(Qt.BrushStyle.NoBrush)
        if hovered:
            p.setPen(QPen(QColor(COL_HOVER), 2.0))
            p.drawRoundedRect(r, radius, radius)
        elif is_s:
            T.paint_metal_frame(p, r, radius, width=1.5)
            T.paint_gold_corners(p, r, radius, length=6.0, width=1.0, inset=3.0, alpha=0.72)
        else:
            T.paint_rim(p, r, radius, outer=rating_c.name(), outer_alpha=175,
                        outer_width=1.1, inner_alpha=195, inner_width=1.2)

        # hover 扫光放在最上层：只铺在卡底会被头像/名字挡住，几乎看不见
        # 白卡反光要淡（否则像蒙了层白纱），深红 S 卡可以给足
        T.paint_shine_sweep(p, r, radius, t,
                            alpha=0.34 if not is_s else 0.58, width_ratio=0.20)

        if t > 0.002:
            p.restore()

        if abs(depth - 1.0) > 0.001:
            p.restore()

    # ------------------------------------------------------------------ #
    # 鼠标交互
    # ------------------------------------------------------------------ #
    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            # 视角切换按钮（头部右侧两个胶囊）
            for mode, rect in self._view_btn_rects.items():
                if rect.contains(pos):
                    self.set_view_mode(mode)
                    super().mousePressEvent(event)
                    return
            # 顶部标题区域：点击 = 弹出阵型选择菜单
            if pos.y() < 46 and pos.x() < 320:
                self._press_header = True
                self._press_slot = None
                self._press_pos = None
                super().mousePressEvent(event)
                return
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
            # 换卡时把进度清零再升起，否则新卡会直接以满格亮带"跳"出来
            self._hover_t = 0.0
            self._animate_hover(1.0 if hover else 0.0)
        in_header = pos.y() < 46 and pos.x() < 320
        self.setCursor(Qt.CursorShape.PointingHandCursor if (hover or in_header)
                       else Qt.CursorShape.ArrowCursor)

        if (self._press_pos is not None and not self._dragging
                and event.buttons() & Qt.MouseButton.LeftButton):
            if (pos.toPoint() - self._press_pos).manhattanLength() >= QApplication.startDragDistance():
                self._begin_slot_drag(pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            if self._press_header:
                self._press_header = False
                if event.position().y() < 46:
                    self._open_formation_menu(event.globalPosition().toPoint())
                super().mouseReleaseEvent(event)
                return
            if self._press_slot is not None and not self._dragging:
                lineup = self.current_lineup()
                if lineup.get(self._press_slot):
                    self._open_slot_menu(self._press_slot, event.globalPosition().toPoint())
        self._press_slot = None
        self._press_pos = None
        self._dragging = False
        super().mouseReleaseEvent(event)

    def _begin_slot_drag(self, pos: QPointF) -> None:
        """拖动场上的球员卡：只抓取该卡片的局部图像作为拖拽影子。

        （早期版本用 self.grab() 抓整张画布，导致拖动时整个画布跟着鼠标走。）
        """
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

        # 先清掉 hover 再抓图，避免影子带有高亮描边或被放大过
        self._hover_slot = None
        self._hover_t = 0.0
        self.update()

        # 只把这一张缩略卡单独渲染成拖拽影子（早期版本抓整张画布，
        # 拖动时整块球场会跟着鼠标跑）
        layout = self._layout()
        w = int(layout["card_w"])
        h = int(layout["card_h"])
        pm = QPixmap(w + 12, h + 12)
        pm.fill(Qt.GlobalColor.transparent)
        pp = QPainter(pm)
        pp.setRenderHint(QPainter.RenderHint.Antialiasing)
        pp.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self._draw_mini_card(pp, QPointF((w + 12) / 2.0, (h + 12) / 2.0), layout, player, slot)
        pp.end()

        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.setPixmap(pm)
        drag.setHotSpot(QPoint(pm.width() // 2, pm.height() // 2))
        self._dragging = True
        drag.exec(Qt.DropAction.MoveAction)
        self._press_slot = None
        self._press_pos = None
        self._dragging = False

    def _open_formation_menu(self, global_pos: QPoint) -> None:
        """阵型下拉菜单。"""
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu{background:#ffffff;color:#1b2836;border:1px solid #d5e0ec;padding:6px;min-width:190px;}"
            "QMenu::item{padding:7px 22px 7px 14px;border-radius:6px;}"
            "QMenu::item:selected{background:#eaf4ff;color:#0f172a;}"
            "QMenu::item:disabled{color:#97a6b8;}"
            "QMenu::separator{height:1px;background:#e4ebf3;margin:5px 8px;}"
        )
        head = menu.addAction(f"选择阵型 · {MODE_NAMES[self.mode]}")
        head.setEnabled(False)
        menu.addSeparator()
        current = self.formations[self.mode]
        for name in FORMATIONS[self.mode]:
            label = FORMATIONS[self.mode][name]["name"]
            if name == current:
                label += "   ✓"
            act = menu.addAction(label)
            act.triggered.connect(lambda _checked=False, n=name: self.set_formation(n))
        menu.exec(global_pos)

    # ------------------------------------------------------------------ #
    # 拖放
    # ------------------------------------------------------------------ #
    def dragEnterEvent(self, event):  # noqa: N802
        if event.mimeData().hasFormat(MIME_PLAYER_ID):
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event):  # noqa: N802
        if event.mimeData().hasFormat(MIME_PLAYER_ID):
            hover = self._slot_at(event.position())
            if hover != self._hover_slot:
                self._hover_slot = hover
                self._hover_t = 0.0
                self._animate_hover(1.0 if hover else 0.0)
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
            moved = lineup[src_slot]
            occupant = lineup.get(target)
            lineup[target] = moved
            if occupant:
                lineup[src_slot] = occupant
            else:
                del lineup[src_slot]
        else:
            lineup[target] = pid

        self._hover_slot = None
        self.update()
        self.lineup_changed.emit(self.mode, dict(lineup))
        event.setDropAction(Qt.DropAction.MoveAction)
        event.accept()

    # ------------------------------------------------------------------ #
    # 点击位置后的下拉选择菜单（浅色）
    # ------------------------------------------------------------------ #
    def _open_slot_menu(self, slot: str, global_pos: QPoint) -> None:
        lineup = self.current_lineup()
        label = dict((s[0], s[1]) for s in self._spec()["slots"]).get(slot, slot)
        current = lineup.get(slot)

        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu{background:#ffffff;color:#1b2836;border:1px solid #d5e0ec;padding:6px;min-width:210px;}"
            "QMenu::item{padding:7px 22px 7px 14px;border-radius:6px;}"
            "QMenu::item:selected{background:#eaf4ff;color:#0f172a;}"
            "QMenu::item:disabled{color:#97a6b8;}"
            "QMenu::separator{height:1px;background:#e4ebf3;margin:5px 8px;}"
        )

        header = menu.addAction(f"{slot} · {label}")
        header.setEnabled(False)
        menu.addSeparator()

        if current and current in self.players:
            act_remove = menu.addAction("移除该位置球员")
            act_remove.triggered.connect(lambda _checked=False: self._clear_slot(slot))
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

    def resizeEvent(self, event):  # noqa: N802
        self._hover_slot = None
        self.update()
        super().resizeEvent(event)
