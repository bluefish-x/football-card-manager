# -*- coding: utf-8 -*-
"""player_card.py —— 球员卡自定义组件

对外提供：
* PlayerCard        —— 左侧球员列表面板中使用的大卡（头像在上部、属性色块在下部）
* paint_avatar()    —— 头像绘制工具函数（支持圆角裁剪与无头像占位）
* get_avatar_pixmap() —— 带缓存的头像加载

视觉参考 FC 足球游戏球员卡：浅色渐变底、圆角头像、号码徽章、等级色块。
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

from PyQt6.QtCore import (
    QEasingCurve, QPoint, QPointF, QRectF, QSize, Qt, QTimer, QVariantAnimation, pyqtSignal,
)
from PyQt6.QtGui import (
    QColor, QDrag, QFont, QFontMetricsF, QLinearGradient, QPainter,
    QPainterPath, QPen, QPixmap, QIcon,
)
from PyQt6.QtWidgets import QApplication, QMenu, QSizePolicy, QWidget

from data_manager import (
    LEVEL_COLORS, LEVELS, Player, STAT_KEYS, STAT_LABELS,
)
import theme as T
from theme import (
    AMBER, AMBER_INK, AMBER_LINE, BG_0, BG_50, BRAND, CARD_BG_BOTTOM, CARD_BG_TOP,
    CARD_BORDER, FONT_BASE, FONT_CAPTION, FONT_LG, FONT_MD, FONT_SM, GOLD, INK_400, INK_700,
    INK_800, LINE_100, LINE_150, LINE_200,
)

# --------------------------------------------------------------------------- #
# 主题色（全部来自 theme.py 的 token，改一处即可全局生效）
# --------------------------------------------------------------------------- #
COL_BG_TOP = CARD_BG_TOP
COL_BG_BOTTOM = CARD_BG_BOTTOM
COL_BORDER = CARD_BORDER
COL_TEXT = INK_800
COL_SUBTEXT = INK_400
COL_ACCENT = BRAND
COL_SELECT = "#22303d"     # 选中描边：深墨，避免绿色与评级色/球场撞色
COL_HOVER = GOLD

#: 拖拽用的 MIME 类型，与 lineup_canvas 约定的数据格式
MIME_PLAYER_ID = "application/x-player-id"

_AVATAR_CACHE: Dict[str, QPixmap] = {}


# --------------------------------------------------------------------------- #
# 头像工具
# --------------------------------------------------------------------------- #

def get_avatar_pixmap(path: str) -> Optional[QPixmap]:
    """加载头像并缓存；路径无效返回 None。"""
    if not path:
        return None
    if path in _AVATAR_CACHE:
        return _AVATAR_CACHE[path]
    p = Path(path)
    if not p.exists():
        return None
    pm = QPixmap(str(p))
    if pm.isNull():
        return None
    _AVATAR_CACHE[path] = pm
    return pm


def paint_avatar(painter: QPainter, rect: QRectF, radius: float,
                 path: str, fallback_text: str = "", dark: bool = False) -> None:
    """在指定矩形内绘制圆角头像；无图时绘制渐变底色 + 人形剪影 + 首字。

    dark=True 用于 S 级深红卡：占位改深红底 + 金色剪影，避免浅灰蓝块在深色卡上
    看起来像一块没加载出来的图。
    """
    clip = QPainterPath()
    clip.addRoundedRect(rect, radius, radius)

    painter.save()
    painter.setClipPath(clip)

    pm = get_avatar_pixmap(path)
    if pm is not None:
        # 等比缩放到"刚好铺满"矩形（cover），再居中裁剪 —— 不能额外放大，
        # 否则 118px 的头像框会把整张照片放大 1.6 倍，只剩脸部局部。
        target_w = int(rect.width()) + 1
        target_h = int(rect.height()) + 1
        scaled = pm.scaled(
            target_w, target_h,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        sx = rect.center().x() - scaled.width() / 2.0
        sy = rect.center().y() - scaled.height() / 2.0
        painter.drawPixmap(QPointF(sx, sy), scaled)
    else:
        # 无头像：浅色渐变 + 人形剪影（S 卡走深红 + 金剪影）
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        if dark:
            grad.setColorAt(0.0, QColor("#8d1b24"))
            grad.setColorAt(1.0, QColor("#4a0b12"))
        else:
            grad.setColorAt(0.0, QColor("#e8f0f9"))
            grad.setColorAt(1.0, QColor("#cfdcea"))
        painter.fillPath(clip, grad)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(232, 196, 138, 92) if dark else QColor(118, 148, 180, 105))
        head_r = rect.width() * 0.155
        cx = rect.center().x()
        head_y = rect.top() + rect.height() * 0.34
        painter.drawEllipse(QPointF(cx, head_y), head_r, head_r)
        body_w = rect.width() * 0.46
        body_h = rect.height() * 0.40
        body = QRectF(cx - body_w / 2.0, head_y + head_r * 1.25, body_w, body_h)
        painter.drawRoundedRect(body, body_w * 0.45, body_w * 0.45)

        if fallback_text:
            painter.setPen(QColor(247, 224, 164, 140) if dark else QColor(90, 120, 155, 120))
            f = QFont("Microsoft YaHei UI")
            f.setPixelSize(max(13, int(min(rect.width(), rect.height()) * 0.34)))
            f.setWeight(QFont.Weight.Black)
            painter.setFont(f)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, fallback_text[:1])
    painter.restore()


def level_icon(color_hex: str, size: int = 14) -> QIcon:
    """生成等级色块图标，用于下拉框/菜单中的色标。"""
    pm = QPixmap(size + 6, size + 6)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color_hex))
    p.drawRoundedRect(QRectF(2, 2, size, size), 3, 3)
    p.end()
    return QIcon(pm)


# --------------------------------------------------------------------------- #
# 球员卡
# --------------------------------------------------------------------------- #

class PlayerCard(QWidget):
    """球员卡组件（列表与详情通用）。

    布局：左侧圆角头像（右下角带号码徽章），右侧姓名 + 位置胶囊，
    底部一行 6 个等级色块（块内上方为等级字母、下方为属性中文名）。

    signals:
        clicked          —— 单击卡片，携带球员 id（用于选中态同步）
        double_clicked   —— 双击卡片，携带球员 id（用于打开编辑框）
        edit_requested   —— 右键菜单选择"编辑"
        delete_requested —— 右键菜单选择"删除"
    """

    clicked = pyqtSignal(str)
    double_clicked = pyqtSignal(str)
    edit_requested = pyqtSignal(str)
    delete_requested = pyqtSignal(str)

    CARD_W = 300
    CARD_H = 194
    #: 宫格（缩略）视图下的卡片尺寸
    COMPACT_W = 150
    COMPACT_H = 206

    def __init__(self, player: Player, avatar_path: str = "", parent: QWidget | None = None,
                 compact: bool = False):
        super().__init__(parent)
        self.player = player
        self.avatar_path = avatar_path
        self._compact = bool(compact)

        self._hover = False
        self._selected = False
        self._on_field = False
        self._press_pos: Optional[QPoint] = None

        if self._compact:
            self.setFixedSize(self.COMPACT_W, self.COMPACT_H)
        else:
            self.setFixedSize(self.CARD_W, self.CARD_H)
        # 自定义控件必须显式声明尺寸策略与 sizeHint，
        # 否则 QVBoxLayout 会按 sizeHint(-1,-1) 把它当成 0 高压缩。
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.DefaultContextMenu)
        tip = f"{player.name}  ·  {player.position}  ·  #{player.number}"
        if player.special:
            tip += f"\n特殊能力：{player.special}"
        if player.note:
            tip += f"\n注解：{player.note}"
        self.setToolTip(tip)

        # ---------- 动效状态（v1.4） ----------
        self._lift = 0.0     # hover 抬升进度 0~1（驱动上浮、阴影加深、描边变粗）
        self._intro = 1.0    # 入场进度 0~1（驱动淡入 + 上浮）
        self._lift_anim = QVariantAnimation(self)
        self._lift_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._lift_anim.valueChanged.connect(self._on_lift_value)
        self._intro_anim = QVariantAnimation(self)
        self._intro_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._intro_anim.valueChanged.connect(self._on_intro_value)

    # ------------------------- 外部状态 ------------------------- #
    def sizeHint(self) -> QSize:  # noqa: N802
        """告诉布局系统卡片的固定尺寸。"""
        return self.size()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.size()

    def set_selected(self, selected: bool) -> None:
        """设置选中态（绿色描边），由主窗口统一管理互斥选中。"""
        if self._selected != selected:
            self._selected = selected
            self.update()

    def set_on_field(self, on_field: bool) -> None:
        """标记该球员是否已在当前阵容中（左侧显示绿色竖条）。"""
        if self._on_field != on_field:
            self._on_field = on_field
            self.update()

    # ------------------------- 绘制 ------------------------- #
    def enterEvent(self, event):  # noqa: N802
        self._hover = True
        self._animate_lift(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event):  # noqa: N802
        self._hover = False
        self._animate_lift(0.0)
        super().leaveEvent(event)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        # ---------- 入场淡入 + hover 上浮（整体位移，不动控件几何） ----------
        lift = self._lift
        intro = self._intro
        if intro < 0.995:
            p.setOpacity(0.18 + 0.82 * intro)
        if intro < 0.995 or lift > 0.004:
            p.translate(0.0, (1.0 - intro) * 12.0 - lift * 1.2)

        if self._compact:
            self._paint_compact(p)
            return

        rect = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        radius = T.RADIUS_LG

        # 球员综合评分（六项平均）决定这张卡的主色；S 级另走专属材质
        rating = self.player.rating_level()
        rating_c = QColor(LEVEL_COLORS[rating])
        is_s = T.is_s(rating)
        ink_main = QColor(T.S_INK) if is_s else QColor(COL_TEXT)
        ink_sub = QColor(T.S_SUB) if is_s else QColor(COL_SUBTEXT)

        # ---------- 卡片投影 + 背景 ----------
        T.paint_contact_shadow(p, rect, radius, depth=7.0 + lift * 5.0,
                               alpha=int(76 + lift * 38))

        if is_s:
            # S 卡无论悬浮/选中都保留深红卡背，只靠边框与反光表达状态
            grad = T.s_card_gradient(rect)
        else:
            grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        if self._selected and not is_s:
            # 选中底不再用绿：中性冷白 + 极淡评级色，绿色留给球场
            grad.setColorAt(0.0, QColor("#fbfcfe"))
            grad.setColorAt(1.0, QColor(T.mix("#eef2f8", rating_c.name(), 0.14)))
        elif self._hover and not is_s:
            grad.setColorAt(0.0, QColor(T.mix(COL_BG_TOP, "#ffffff", lift))
                                if lift < 0.999 else QColor("#ffffff"))
            grad.setColorAt(1.0, QColor(T.mix(COL_BG_BOTTOM, "#eaf3ff", 0.45 + 0.55 * lift)))
        elif not is_s:
            grad.setColorAt(0.0, QColor(COL_BG_TOP))
            grad.setColorAt(1.0, QColor(COL_BG_BOTTOM))

        p.setBrush(grad)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(rect, radius, radius)

        if is_s:
            T.paint_diagonal_texture(p, rect, radius, alpha=14, step=8.0, color="#ffffff")
            T.paint_s_vignette(p, rect, radius, strength=92)

        # 斜向反光 + 内缘高光：让卡面像一块光滑的塑料面板（悬浮时反光加强）
        T.paint_gloss(p, rect, radius, strength=0.20 + 0.12 * lift,
                      height_ratio=0.62, direction="diagonal")
        T.paint_inner_glow(p, rect, radius, 128)

        # 顶部评级光带（取综合评分色）+ 向下 8px 的同色辉光
        p.save()
        clip = QPainterPath()
        clip.addRoundedRect(rect, radius, radius)
        p.setClipPath(clip)
        top_grad = QLinearGradient(rect.left(), rect.top(), rect.right(), rect.top())
        c = QColor(rating_c)
        c.setAlpha(238)
        top_grad.setColorAt(0.0, c)
        c2 = QColor(c)
        c2.setAlphaF(0.55)
        top_grad.setColorAt(0.72, c2)
        c3 = QColor(c)
        c3.setAlpha(0)
        top_grad.setColorAt(1.0, c3)
        p.setBrush(top_grad)
        p.drawRect(QRectF(rect.left(), rect.top(), rect.width(), 4.0))
        # 光带顶边高光：S 卡用金色细线，普通卡用纯白
        if is_s:
            p.setBrush(QColor(T.S_GOLD_LIGHT))
            p.drawRect(QRectF(rect.left(), rect.top(), rect.width(), 1.6))
        else:
            p.setBrush(QColor(255, 255, 255, 190))
            p.drawRect(QRectF(rect.left(), rect.top(), rect.width(), 1.0))

        glow = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.top() + 14)
        g0 = QColor(rating_c)
        g0.setAlphaF(0.20)
        g1 = QColor(rating_c)
        g1.setAlphaF(0.0)
        glow.setColorAt(0.0, g0)
        glow.setColorAt(1.0, g1)
        p.setBrush(glow)
        p.drawRect(QRectF(rect.left(), rect.top(), rect.width(), 14.0))
        p.restore()

        # ---------- 头像 ----------
        pad = 12.0
        avatar_rect = QRectF(rect.left() + pad, rect.top() + pad + 2, 118, 118)
        paint_avatar(p, avatar_rect, 11.0, self.avatar_path, self.player.name, dark=is_s)

        # 头像玻璃反光（只压住上部，不遮脸）
        p.save()
        av_clip = QPainterPath()
        av_clip.addRoundedRect(avatar_rect, 11.0, 11.0)
        p.setClipPath(av_clip)
        T.paint_gloss(p, avatar_rect, 11.0, strength=0.24, height_ratio=0.40)
        p.restore()

        # 头像描边：S 卡换成金色细框
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(188, 206, 226, 170) if not is_s else QColor(T.S_GOLD), 1.0))
        p.drawRoundedRect(avatar_rect, 11.0, 11.0)

        # ---------- 号码徽章（取综合评分色） ----------
        badge_c = QPointF(avatar_rect.right() - 4, avatar_rect.bottom() - 4)
        badge_r = 21.0
        if is_s:
            metal = QLinearGradient(QPointF(badge_c.x() - badge_r, badge_c.y() - badge_r),
                                    QPointF(badge_c.x() + badge_r, badge_c.y() + badge_r))
            metal.setColorAt(0.0, QColor(T.S_GOLD_LIGHT))
            metal.setColorAt(0.5, QColor(T.S_GOLD))
            metal.setColorAt(1.0, QColor(T.S_GOLD_DEEP))
            p.setPen(QPen(QColor(T.S_GOLD_LIGHT), 1.3))
            p.setBrush(metal)
        else:
            p.setPen(QPen(QColor(255, 255, 255, 232), 1.6))
            p.setBrush(rating_c)
        p.drawEllipse(badge_c, badge_r, badge_r)
        # 外圈一道极细深色，掐出珐琅徽章的硬边
        ring = QColor(T.S_GOLD_DEEP if is_s else rating_c.darker(150))
        ring.setAlpha(150 if is_s else 120)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(ring, 0.9))
        p.drawEllipse(badge_c, badge_r + 0.7, badge_r + 0.7)
        # 徽章左上角高光
        p.save()
        badge_clip = QPainterPath()
        badge_clip.addEllipse(badge_c, badge_r - 1, badge_r - 1)
        p.setClipPath(badge_clip)
        T.paint_gloss(p, QRectF(badge_c.x() - badge_r, badge_c.y() - badge_r,
                               badge_r * 2, badge_r * 2), badge_r, strength=0.58, height_ratio=0.52)
        p.restore()

        p.setPen(QColor("#4a1013") if is_s else T.ink_on(rating_c.name()))
        p.setFont(T.display_font(19, QFont.Weight.Bold))
        p.drawText(QRectF(badge_c.x() - badge_r, badge_c.y() - badge_r, badge_r * 2, badge_r * 2),
                   Qt.AlignmentFlag.AlignCenter, str(self.player.number))

        # ---------- 右侧信息区 ----------
        info_x = avatar_rect.right() + 14
        info_w = rect.right() - pad - info_x

        # 姓名
        name_font = T.font(FONT_LG, QFont.Weight.DemiBold)
        p.setFont(name_font)
        p.setPen(ink_main)
        fm = QFontMetricsF(name_font)
        elided = fm.elidedText(self.player.name, Qt.TextElideMode.ElideRight, info_w)
        p.drawText(QRectF(info_x, rect.top() + 16, info_w, 28),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided)

        # 位置胶囊
        pos_font = T.font(FONT_SM, QFont.Weight.DemiBold)
        p.setFont(pos_font)
        fm2 = QFontMetricsF(pos_font)
        pill_w = min(info_w, fm2.horizontalAdvance(self.player.position) + 26)
        pill = QRectF(info_x, rect.top() + 50, pill_w, 24)
        if is_s:
            chip = QColor(255, 255, 255)
            chip.setAlpha(26)
            p.setBrush(chip)
            p.setPen(QPen(T.color(T.S_GOLD, 0.59), 1.0))
        else:
            p.setBrush(QColor(BG_50))
            p.setPen(QPen(QColor(LINE_100), 1.0))
        p.drawRoundedRect(pill, 12, 12)
        p.setPen(QColor(T.S_INK) if is_s else ink_sub)
        p.drawText(pill, Qt.AlignmentFlag.AlignCenter, self.player.position)

        # 综合评分徽章（颜色 = 六项平均折算出的等级色）
        overall = self.player.rating_level()
        oc = QColor(LEVEL_COLORS[overall])
        ob = QRectF(pill.right() + 8, pill.top(), 54, 24)
        if ob.right() <= rect.right() - pad:
            if is_s:
                fill = QColor(T.S_GOLD)
                fill.setAlpha(38)
                stroke = QColor(T.S_GOLD)
                stroke.setAlpha(215)
                rating_ink = QColor(T.S_GOLD_LIGHT)
            else:
                fill = QColor(oc)
                fill.setAlpha(64)
                stroke = QColor(oc)
                stroke.setAlpha(205)
                rating_ink = T.ink_on(oc.lighter(160).name())
            p.setBrush(fill)
            p.setPen(QPen(stroke, 1.1))
            p.drawRoundedRect(ob, 12, 12)
            p.setPen(rating_ink)
            # 数字用窄体比分字体、中文用黑体 —— 混排时各取所长
            num_font = T.display_font(15, QFont.Weight.Bold, spacing=0.6)
            lab_font = T.font(FONT_CAPTION, QFont.Weight.DemiBold)
            num_w = QFontMetricsF(num_font).horizontalAdvance(overall)
            lab_w = QFontMetricsF(lab_font).horizontalAdvance("综合")
            gap = 3.0
            x0 = ob.center().x() - (num_w + gap + lab_w) / 2.0
            p.setFont(num_font)
            p.drawText(QRectF(x0 - 1.0, ob.top(), num_w + 4.0, ob.height()),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, overall)
            p.setFont(lab_font)
            p.drawText(QRectF(x0 + num_w + gap, ob.top() + 1.0, lab_w + 4.0, ob.height() - 2.0),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "综合")

        # 特殊能力标签（自由文本，留空则不显示）
        if self.player.special:
            sp_font = T.font(FONT_CAPTION, QFont.Weight.DemiBold)
            p.setFont(sp_font)
            fms = QFontMetricsF(sp_font)
            spec_text = fms.elidedText(self.player.special,
                                       Qt.TextElideMode.ElideRight, info_w - 16)
            sp = QRectF(info_x, rect.top() + 84, info_w, 22)
            if is_s:
                sp_fill = QColor(T.S_GOLD)
                sp_fill.setAlpha(30)
                p.setBrush(sp_fill)
                p.setPen(QPen(T.color(T.S_GOLD, 0.70), 1.0))
            else:
                p.setBrush(QColor(AMBER))
                p.setPen(QPen(QColor(AMBER_LINE), 1.0))
            p.drawRoundedRect(sp, 11, 11)
            p.setPen(QColor(T.S_GOLD_LIGHT if is_s else AMBER_INK))
            p.drawText(sp.adjusted(8, 0, -6, 0),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, spec_text)

        # ---------- 属性色块行 ----------
        row_y = rect.top() + 144.0
        row_h = 38.0
        total_w = rect.width() - pad * 2
        gap = 5.0
        block_w = (total_w - gap * 5) / 6.0

        for i, key in enumerate(STAT_KEYS):
            level = self.player.level_of(key)
            color = QColor(LEVEL_COLORS[level])
            bx = rect.left() + pad + i * (block_w + gap)
            block = QRectF(bx, row_y, block_w, row_h)

            # 色块本体（带一点纵向渐变，避免死板）
            block_grad = QLinearGradient(block.topLeft(), block.bottomLeft())
            block_grad.setColorAt(0.0, color.lighter(112))
            block_grad.setColorAt(1.0, color)
            p.setBrush(block_grad)
            if is_s:
                p.setPen(QPen(T.color(T.S_GOLD, 0.47), 0.9))
            else:
                p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(block, 7, 7)

            # 等级字母：明亮底色（金黄/绿）用深字，其余用白字，保证对比度
            dark_text = level in ("B", "C")
            letter_font = T.display_font(16, QFont.Weight.Black, spacing=0.5)
            p.setFont(letter_font)
            if dark_text:
                p.setPen(QColor(255, 255, 255, 80))
                p.drawText(block.adjusted(0.8, -8.8, 0, 0), Qt.AlignmentFlag.AlignCenter, level)
                p.setPen(QColor("#20303f"))
            else:
                p.setPen(QColor(0, 0, 0, 80))
                p.drawText(block.adjusted(0.8, -8.8, 0, 0), Qt.AlignmentFlag.AlignCenter, level)
                p.setPen(QColor("#ffffff"))
            p.drawText(block.adjusted(0, -9.6, 0, 0), Qt.AlignmentFlag.AlignCenter, level)

            # 属性名
            label_font = T.font(FONT_CAPTION, QFont.Weight.DemiBold)
            p.setFont(label_font)
            p.setPen(QColor(32, 48, 63, 205) if dark_text else QColor(255, 255, 255, 235))
            p.drawText(QRectF(block.left(), block.top() + 20, block.width(), 15),
                       Qt.AlignmentFlag.AlignCenter, STAT_LABELS[key])

        # ---------- 边框 / 场上标记 ----------
        if self._selected:
            # 选中用深墨描边（S 卡仍是金），绿色会跟评级色/球衣色打架
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(T.S_GOLD if is_s else COL_SELECT), 2.2))
            p.drawRoundedRect(rect, radius, radius)
        elif self._hover:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(T.S_GOLD if is_s else COL_HOVER).darker(110 if is_s else 115),
                          1.3 + 1.5 * lift))
            p.drawRoundedRect(rect, radius, radius)
        elif is_s:
            T.paint_metal_frame(p, rect, radius, width=2.0)
            T.paint_gold_corners(p, rect, radius, length=10.0, width=1.3, inset=6.5)
        else:
            T.paint_rim(p, rect, radius, outer=COL_BORDER, outer_alpha=215,
                        inner_alpha=205, inner_width=1.4)

        if self._on_field:
            # 在场标记：上下渐隐的细条（实心硬条像卡片被切了一刀）
            mark_c = QColor(T.S_GOLD if is_s else COL_SELECT)
            vg = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.bottom())
            # 像贴在卡边缘的一条书签：顶部淡出、底部实
            c0 = QColor(mark_c); c0.setAlpha(34)
            c2 = QColor(mark_c); c2.setAlpha(205)
            vg.setColorAt(0.0, c0)
            vg.setColorAt(0.72, c2)
            vg.setColorAt(1.0, c2)
            p.setBrush(vg)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(rect.left() + 2.6, rect.top() + 8, 2.6, rect.height() - 16), 1.3, 1.3)

    # ------------------------- 宫格缩略卡 ------------------------- #
    def _paint_compact(self, p: QPainter) -> None:
        """宫格视图使用的竖版缩略卡：头像在上，姓名、位置、能力标签居中，
        6 项属性排成 2 行 3 列的小色块。"""
        lift = self._lift          # 宫格卡与列表卡共用同一套抬升进度
        rect = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        radius = 13.0
        pad = 7.0
        player = self.player
        rating = player.rating_level()
        rating_c = QColor(LEVEL_COLORS[rating])
        is_s = T.is_s(rating)

        # 投影 + 背景
        T.paint_contact_shadow(p, rect, radius, depth=6.0 + lift * 4.5,
                               alpha=int(68 + lift * 36))

        if is_s:
            grad = T.s_card_gradient(rect)
        else:
            grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        if self._selected and not is_s:
            grad.setColorAt(0.0, QColor("#fdfefe"))
            grad.setColorAt(1.0, QColor(T.mix("#f0f4f9", rating_c.name(), 0.12)))
        elif self._hover and not is_s:
            grad.setColorAt(0.0, QColor("#ffffff"))
            grad.setColorAt(1.0, QColor(T.mix(COL_BG_BOTTOM, "#eaf3ff", 0.45 + 0.55 * lift)))
        elif not is_s:
            grad.setColorAt(0.0, QColor(COL_BG_TOP))
            grad.setColorAt(1.0, QColor(COL_BG_BOTTOM))
        p.setBrush(grad)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(rect, radius, radius)

        if is_s:
            T.paint_diagonal_texture(p, rect, radius, alpha=13, step=7.0, color="#ffffff")
            T.paint_s_vignette(p, rect, radius, strength=104)

        # 斜向反光 + 内缘高光（悬浮时反光加强）
        T.paint_gloss(p, rect, radius, strength=0.18 + 0.12 * lift,
                      height_ratio=0.46, direction="diagonal")
        T.paint_inner_glow(p, rect, radius, 118)

        # 顶部评级光带 + 同色辉光
        p.save()
        clip = QPainterPath()
        clip.addRoundedRect(rect, radius, radius)
        p.setClipPath(clip)
        top_grad = QLinearGradient(rect.left(), rect.top(), rect.right(), rect.top())
        c = QColor(rating_c)
        c.setAlpha(236)
        top_grad.setColorAt(0.0, c)
        c2 = QColor(c)
        c2.setAlpha(0)
        top_grad.setColorAt(1.0, c2)
        p.setBrush(top_grad)
        p.drawRect(QRectF(rect.left(), rect.top(), rect.width(), 3.6))
        glow = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.top() + 12)
        g0 = QColor(rating_c)
        g0.setAlphaF(0.18)
        g1 = QColor(rating_c)
        g1.setAlphaF(0.0)
        glow.setColorAt(0.0, g0)
        glow.setColorAt(1.0, g1)
        p.setBrush(glow)
        p.drawRect(QRectF(rect.left(), rect.top(), rect.width(), 12.0))
        p.restore()

        # 头像（加玻璃反光）
        av = QRectF(rect.left() + pad, rect.top() + pad + 3, rect.width() - pad * 2, 80)
        paint_avatar(p, av, 8.0, self.avatar_path, player.name, dark=is_s)
        p.save()
        av_clip = QPainterPath()
        av_clip.addRoundedRect(av, 8.0, 8.0)
        p.setClipPath(av_clip)
        T.paint_gloss(p, av, 8.0, strength=0.24, height_ratio=0.38)
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(188, 206, 226, 170), 1.0))
        p.drawRoundedRect(av, 8.0, 8.0)

        # 号码徽章（头像左下角，评级色 + 高光）
        badge_r = 14.0
        bc = QPointF(av.left() + badge_r + 3, av.bottom() - badge_r - 3)
        if is_s:
            metal = QLinearGradient(QPointF(bc.x() - badge_r, bc.y() - badge_r),
                                    QPointF(bc.x() + badge_r, bc.y() + badge_r))
            metal.setColorAt(0.0, QColor(T.S_GOLD_LIGHT))
            metal.setColorAt(0.52, QColor(T.S_GOLD))
            metal.setColorAt(1.0, QColor(T.S_GOLD_DEEP))
            p.setBrush(metal)
            p.setPen(QPen(QColor(T.S_GOLD_LIGHT), 1.1))
        else:
            p.setBrush(rating_c)
            p.setPen(QPen(QColor(255, 255, 255, 220), 1.3))
        p.drawEllipse(bc, badge_r, badge_r)
        p.save()
        bc_path = QPainterPath()
        bc_path.addEllipse(bc, badge_r - 1, badge_r - 1)
        p.setClipPath(bc_path)
        T.paint_gloss(p, QRectF(bc.x() - badge_r, bc.y() - badge_r, badge_r * 2, badge_r * 2),
                      badge_r, strength=0.46, height_ratio=0.5)
        p.restore()
        p.setPen(QColor("#4a1013") if is_s else T.ink_on(rating_c.name()))
        p.setFont(T.display_font(13, QFont.Weight.Bold, spacing=0.3))
        p.drawText(QRectF(bc.x() - badge_r, bc.y() - badge_r, badge_r * 2, badge_r * 2),
                   Qt.AlignmentFlag.AlignCenter, str(player.number))

        # 姓名
        name_font = T.font(13, QFont.Weight.DemiBold)
        p.setFont(name_font)
        p.setPen(QColor(T.S_INK if is_s else COL_TEXT))
        fm = QFontMetricsF(name_font)
        p.drawText(QRectF(rect.left() + 6, av.bottom() + 3, rect.width() - 12, 18),
                   Qt.AlignmentFlag.AlignCenter,
                   fm.elidedText(player.name, Qt.TextElideMode.ElideRight, rect.width() - 14))

        # 位置 · 综合等级（文字随评级色，加深一档保证可读）
        p.setFont(T.font(FONT_CAPTION))
        p.setPen(QColor(T.S_SUB if is_s else rating_c.darker(118)))
        p.drawText(QRectF(rect.left() + 6, av.bottom() + 22, rect.width() - 12, 14),
                   Qt.AlignmentFlag.AlignCenter,
                   f"{player.position} · {player.rating_level()} 综合")

        # 特殊能力标签（留空则不画，但占位保持一致）
        if player.special:
            sp_font = T.font(9, QFont.Weight.DemiBold)
            p.setFont(sp_font)
            sp = QRectF(rect.left() + pad, av.bottom() + 37, rect.width() - pad * 2, 15)
            if is_s:
                sp_fill = QColor(T.S_GOLD)
                sp_fill.setAlpha(30)
                p.setBrush(sp_fill)
                p.setPen(QPen(T.color(T.S_GOLD, 0.70), 1.0))
            else:
                p.setBrush(QColor(AMBER))
                p.setPen(QPen(QColor(AMBER_LINE), 1.0))
            p.drawRoundedRect(sp, 8, 8)
            p.setPen(QColor(T.S_GOLD_LIGHT if is_s else AMBER_INK))
            p.drawText(sp.adjusted(6, 0, -4, 0),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       QFontMetricsF(sp_font).elidedText(
                           player.special, Qt.TextElideMode.ElideRight, sp.width() - 12))

        # 6 项属性：2 行 3 列（放大字号，减轻拥挤感）
        block_w = (rect.width() - pad * 2 - 6.0) / 3.0
        block_h = 19.0
        # 属性块顶边固定，有无特殊能力时两行色块都在同一高度，整排视觉对齐
        y0 = rect.top() + 147.0
        for i, key in enumerate(STAT_KEYS):
            row, col = divmod(i, 3)
            level = player.level_of(key)
            level_c = QColor(LEVEL_COLORS[level])
            block = QRectF(rect.left() + pad + col * (block_w + 3.0),
                           y0 + row * (block_h + 3.0), block_w, block_h)
            bg = QLinearGradient(block.topLeft(), block.bottomLeft())
            bg.setColorAt(0.0, level_c.lighter(120))
            bg.setColorAt(1.0, level_c.darker(104))
            p.setBrush(bg)
            if is_s:
                p.setPen(QPen(T.color(T.S_GOLD, 0.55), 0.9))
            else:
                p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(block, 4, 4)
            T.paint_gloss(p, block, 4, strength=0.28, height_ratio=0.45)

            ink = T.INK_BY_LEVEL.get(level, QColor("#ffffff"))
            p.setFont(T.display_font(12, QFont.Weight.Black, spacing=0.4))
            p.setPen(ink)
            p.drawText(block.adjusted(5, 0, 0, 0),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, level)

            p.setFont(T.font(9))
            label_ink = QColor(ink)
            label_ink.setAlpha(215)
            p.setPen(label_ink)
            p.drawText(block.adjusted(0, 0, -4, 0),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       STAT_LABELS[key])

        # 边框：默认即带评级色，让等级一眼可辨
        p.setBrush(Qt.BrushStyle.NoBrush)
        if self._selected:
            p.setPen(QPen(QColor(T.S_GOLD if is_s else COL_SELECT), 2.0))
        elif self._hover:
            p.setPen(QPen(QColor(T.S_GOLD if is_s else COL_HOVER).darker(110 if is_s else 115),
                          1.3 + 1.4 * lift))
        elif is_s:
            T.paint_metal_frame(p, rect, radius, width=1.7, glow=False)
            T.paint_gold_corners(p, rect, radius, length=9.0, width=1.2, inset=4.0)
        else:
            T.paint_rim(p, rect, radius, outer=rating_c.name(), outer_alpha=165,
                        outer_width=1.1, inner_alpha=200, inner_width=1.3)

        if self._on_field:
            mark_c = QColor(T.S_GOLD if is_s else COL_SELECT)
            vg = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.bottom())
            c0 = QColor(mark_c); c0.setAlpha(30)
            c2 = QColor(mark_c); c2.setAlpha(195)
            vg.setColorAt(0.0, c0)
            vg.setColorAt(0.72, c2)
            vg.setColorAt(1.0, c2)
            p.setBrush(vg)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(rect.left() + 2.4, rect.top() + 6, 2.4, rect.height() - 12), 1.2, 1.2)

    # ------------------------- 动效 ------------------------- #
    def _on_lift_value(self, value) -> None:
        """hover 抬升动画帧回调。"""
        self._lift = float(value)
        self.update()

    def _on_intro_value(self, value) -> None:
        """入场动画帧回调。"""
        self._intro = float(value)
        self.update()

    def _animate_lift(self, target: float) -> None:
        """把抬升进度缓动到 target（1.0 = 悬浮，0.0 = 落回）。"""
        a = self._lift_anim
        a.stop()
        a.setStartValue(float(self._lift))
        a.setEndValue(float(target))
        # 抬升稍快、回落稍慢，手感更像实体卡片被吸起来
        a.setDuration(170 if target >= self._lift else 240)
        a.start()

    def play_intro(self, delay_ms: int = 0) -> None:
        """播放一次入场动画（从左面板刷新时按序错峰调用）。"""
        self._intro = 0.0
        self.update()
        if delay_ms <= 0:
            self._run_intro()
        else:
            QTimer.singleShot(int(delay_ms), self._run_intro)

    def _run_intro(self) -> None:
        try:
            a = self._intro_anim
            a.stop()
            a.setStartValue(0.0)
            a.setEndValue(1.0)
            a.setDuration(430)
            a.start()
        except RuntimeError:
            pass    # 控件已被 deleteLater（列表重建），忽略

    # ------------------------- 交互 ------------------------- #
    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.position().toPoint()
            self.clicked.emit(self.player.id)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._press_pos is None or not (event.buttons() & Qt.MouseButton.LeftButton):
            return
        offset = (event.position().toPoint() - self._press_pos).manhattanLength()
        if offset >= QApplication.startDragDistance():
            self._start_drag()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        self._press_pos = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.double_clicked.emit(self.player.id)
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event):  # noqa: N802
        """右键菜单：编辑 / 删除。"""
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu{background:#ffffff;color:#1b2836;border:1px solid #d5e0ec;padding:6px;}"
            "QMenu::item{padding:7px 26px 7px 18px;border-radius:6px;}"
            "QMenu::item:selected{background:#eaf4ff;color:#0f172a;}"
        )
        act_edit = menu.addAction("编辑球员")
        act_del = menu.addAction("删除球员")
        chosen = menu.exec(event.globalPos())
        if chosen == act_edit:
            self.edit_requested.emit(self.player.id)
        elif chosen == act_del:
            self.delete_requested.emit(self.player.id)

    def _start_drag(self) -> None:
        """把球员拖到阵容画布：携带球员 id。"""
        from PyQt6.QtCore import QMimeData  # 局部导入，避免顶层无用依赖

        mime = QMimeData()
        mime.setData(MIME_PLAYER_ID, self.player.id.encode("utf-8"))
        mime.setText(self.player.name)

        drag = QDrag(self)
        drag.setMimeData(mime)
        pm: QPixmap = self.grab()
        pm = pm.scaled(int(pm.width() * 0.72), int(pm.height() * 0.72),
                       Qt.AspectRatioMode.KeepAspectRatio,
                       Qt.TransformationMode.SmoothTransformation)
        drag.setPixmap(pm)
        drag.setHotSpot(QPoint(pm.width() // 2, pm.height() // 2))
        drag.exec(Qt.DropAction.MoveAction)
        self._press_pos = None
