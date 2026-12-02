# -*- coding: utf-8 -*-
"""theme.py —— 设计 token 层（颜色 / 字号 / 圆角 / 间距）与通用质感绘制工具

把所有散落在各处的硬编码色值与字号收在这里，改一处即可全局生效：
* 颜色   —— 品牌绿、中性灰阶、草皮三色、强调色，等级六色直接复用 data_manager.LEVEL_COLORS
* 字号   —— 10 / 12 / 14 / 16 / 19 / 24 六档，禁止再随手写 9、11、13
* 质感   —— paint_gloss() 斜向反光、paint_inner_glow() 内高光描边、ink_on() 按背景亮度自动选字色

本模块只做表现层，不承载业务逻辑。
"""

from __future__ import annotations

import os
from typing import Dict, Optional, Tuple

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient

from data_manager import LEVEL_COLORS, LEVELS

# --------------------------------------------------------------------------- #
# 颜色 token
# --------------------------------------------------------------------------- #

# 品牌
BRAND = "#16a34a"
BRAND_DEEP = "#128043"
BRAND_BRIGHT = "#2ecb6f"
BRAND_TINT = "#e7f6ee"

# 中性灰阶（越靠后越深）
BG_0 = "#ffffff"        # 卡片 / 面板底
BG_50 = "#f7fafd"       # 浅底
BG_100 = "#f3f7fb"      # 侧栏
BG_200 = "#eef3f8"      # 窗口底
BG_300 = "#e6edf5"      # 画布渐变底

INK_900 = "#0e1a27"
INK_800 = "#152232"
INK_700 = "#1b2836"
INK_600 = "#3d5166"
INK_500 = "#5a6b80"
INK_400 = "#67788d"
INK_300 = "#8a99ab"

LINE_200 = "#b9cade"
LINE_150 = "#ccd7e4"
LINE_100 = "#dfe7f1"
LINE_50 = "#e9f0f7"

# 画布 / 草皮
CANVAS_TOP = "#f4f8fc"
CANVAS_BOTTOM = "#d7e2ef"
STAGE = "#ffffff"
GRASS_TOP = "#6ecb87"
GRASS_MID = "#52bb6f"
GRASS_BOTTOM = "#43a95e"
GRASS_SHEEN = "#8fdea4"

# 卡片
CARD_BG_TOP = "#ffffff"
CARD_BG_BOTTOM = "#e7eff9"
CARD_BORDER = "#d5e0ec"

# 强调
GOLD = "#f0a500"
AMBER = "#fff7e3"
AMBER_LINE = "#f0dcb0"
AMBER_INK = "#a9720a"

#: 等级色（S 深红 / A 橙 / B 金黄 / C 绿 / D 蓝 / E 灰）
LEVEL = LEVEL_COLORS

# --------------------------------------------------------------------------- #
# 字号 token（px）
# --------------------------------------------------------------------------- #
FONT_CAPTION = 10   # 卡面极小标注（属性名、特殊能力）
FONT_SM = 12        # 辅助文字、副标题
FONT_BASE = 14      # 正文
FONT_MD = 16        # 小节标题、卡面姓名（宫格）
FONT_LG = 19        # 页面标题、大卡姓名
FONT_XL = 24        # 品牌名

# --------------------------------------------------------------------------- #
# 圆角 / 间距 token
# --------------------------------------------------------------------------- #
RADIUS_SM = 6.0
RADIUS_MD = 9.0
RADIUS_LG = 14.0
RADIUS_XL = 18.0

SPACE_1 = 4
SPACE_2 = 8
SPACE_3 = 12
SPACE_4 = 16
SPACE_5 = 20

FONT_FAMILY = "Microsoft YaHei UI"

#: 数字 / 号码 / 等级字母专用的"体育感"字体族（Bahnschrift 是 Win10+ 自带的
#: DIN 风格窄体，比分牌、号码、阵型数字用它比中文黑体更硬朗）
DISPLAY_FAMILY = "Segoe UI"
_DISPLAY_INITED = False

_DISPLAY_FONTS = [
    r"C:\Windows\Fonts\bahnschrift.ttf",
    os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Windows\Fonts\bahnschrift.ttf"),
]

#: QFont.Weight -> Bahnschrift 变体前缀
_WEIGHT_STYLE = [
    (QFont.Weight.Black, "Bold"),
    (QFont.Weight.ExtraBold, "Bold"),
    (QFont.Weight.Bold, "Bold"),
    (QFont.Weight.DemiBold, "SemiBold"),
    (QFont.Weight.Medium, "SemiBold"),
]


def init_display_family() -> str:
    """注册 Bahnschrift 字体文件；失败则回退到 Segoe UI。

    必须在 QApplication 创建之后调用（QFontDatabase 依赖 QGuiApplication）。
    返回最终可用的字体族名。
    """
    global DISPLAY_FAMILY, _DISPLAY_INITED
    if _DISPLAY_INITED:
        return DISPLAY_FAMILY
    _DISPLAY_INITED = True

    from PyQt6.QtGui import QFontDatabase   # 局部导入，避免主题层 import 期依赖 Qt app

    for path in _DISPLAY_FONTS:
        try:
            if not os.path.exists(path):
                continue
            fid = QFontDatabase.addApplicationFont(path)
            if fid < 0:
                continue
            families = QFontDatabase.applicationFontFamilies(fid)
            if families:
                DISPLAY_FAMILY = families[0]
                break
        except Exception:
            continue
    return DISPLAY_FAMILY


def display_font(size: int, weight: QFont.Weight = QFont.Weight.Bold,
                 condensed: bool = True, spacing: float = 0.0) -> QFont:
    """数字专用字体：号码、等级字母、阵型数字、比分。

    Bahnschrift 是变量字体，Qt 通过 styleName（如 "Bold SemiCondensed"）选字重与宽度；
    非 Bahnschrift 环境（回退 Segoe UI）时忽略 condensed，只设字重。
    """
    f = QFont(DISPLAY_FAMILY)
    f.setPixelSize(size)
    f.setWeight(weight)
    if DISPLAY_FAMILY == "Bahnschrift":
        style = ""
        for w, name in _WEIGHT_STYLE:
            if weight >= w:
                style = name
                break
        if style and condensed:
            f.setStyleName(f"{style} SemiCondensed")
        elif style:
            f.setStyleName(style)
    if spacing:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return f


# --------------------------------------------------------------------------- #
# 颜色工具
# --------------------------------------------------------------------------- #
def color(hex_str: str, alpha: Optional[float] = None) -> QColor:
    """由十六进制串生成 QColor，可附加 0~1 的 alpha。"""
    c = QColor(hex_str)
    if alpha is not None:
        c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


def mix(hex_a: str, hex_b: str, t: float) -> str:
    """线性混合两个颜色，t=0 取 a，t=1 取 b。"""
    a, b = QColor(hex_a), QColor(hex_b)
    r = round(a.red() + (b.red() - a.red()) * t)
    g = round(a.green() + (b.green() - a.green()) * t)
    bl = round(a.blue() + (b.blue() - a.blue()) * t)
    return f"#{r:02x}{g:02x}{bl:02x}"


def relative_luminance(hex_str: str) -> float:
    """WCAG 相对亮度，用于自动挑文字色。"""
    c = QColor(hex_str)

    def channel(v: int) -> float:
        s = v / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    return (0.2126 * channel(c.red()) + 0.7152 * channel(c.green())
            + 0.0722 * channel(c.blue()))


def ink_on(bg_hex: str) -> QColor:
    """在给定底色上挑对比度更高的文字色（深墨或纯白）。

    金黄（B）、草绿（C）这类高亮度底色会自动用深字，避免白字糊成一片。
    """
    return QColor("#20303f") if relative_luminance(bg_hex) > 0.32 else QColor("#ffffff")


def level_color(level: str) -> QColor:
    """等级 -> QColor。"""
    return QColor(LEVEL.get(level, LEVEL["E"]))


# --------------------------------------------------------------------------- #
# 字体
# --------------------------------------------------------------------------- #
def font(size: int = FONT_BASE, weight: QFont.Weight = QFont.Weight.Normal,
         spacing: float = 0.0) -> QFont:
    """统一字体构造，避免各处重复写 setPixelSize / setWeight。"""
    f = QFont(FONT_FAMILY)
    f.setPixelSize(size)
    f.setWeight(weight)
    if spacing:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return f


# --------------------------------------------------------------------------- #
# 质感绘制
# --------------------------------------------------------------------------- #
def paint_gloss(painter: QPainter, rect: QRectF, radius: float,
                strength: float = 0.42, height_ratio: float = 0.55,
                direction: str = "vertical") -> None:
    """在圆角矩形上层铺一道柔和的镜面反光（模拟光滑塑料/玻璃质感）。

    strength     —— 反光最亮处的白色不透明度
    height_ratio —— 反光覆盖的高度比例（vertical 方向）
    direction    —— "vertical" 自上而下，或 "diagonal" 沿左上到右下
    """
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    painter.save()
    painter.setClipPath(path)

    if direction == "diagonal":
        start = rect.topLeft()
        end = QPointF(rect.left() + rect.width() * 0.72, rect.top() + rect.height() * 0.72)
    else:
        start = rect.topLeft()
        end = QPointF(rect.left(), rect.top() + rect.height() * max(0.05, height_ratio))

    grad = QLinearGradient(start, end)
    c0 = QColor(255, 255, 255)
    c0.setAlphaF(strength)
    c1 = QColor(255, 255, 255)
    c1.setAlphaF(strength * 0.34)
    c2 = QColor(255, 255, 255, 0)
    grad.setColorAt(0.0, c0)
    grad.setColorAt(0.45, c1)
    grad.setColorAt(1.0, c2)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(grad)
    painter.drawRect(rect)
    painter.restore()


def paint_spot_light(painter: QPainter, center: QPointF, radius: float,
                     alpha: float = 0.55) -> None:
    """圆形柔光斑（头像、徽章、按钮上的高光点）。"""
    grad = QRadialGradient(center, max(1.0, radius))
    c0 = QColor(255, 255, 255)
    c0.setAlphaF(alpha)
    c1 = QColor(255, 255, 255)
    c1.setAlphaF(0.0)
    grad.setColorAt(0.0, c0)
    grad.setColorAt(1.0, c1)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(grad)
    painter.drawEllipse(center, radius, radius)


def paint_inner_glow(painter: QPainter, rect: QRectF, radius: float,
                     alpha: int = 132) -> None:
    """沿卡片内缘画一圈 1px 高光，让边缘有"切边玻璃"的立体感。"""
    inner = rect.adjusted(0.7, 0.7, -0.7, -0.7)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(255, 255, 255, alpha), 1.0))
    painter.drawRoundedRect(inner, max(1.0, radius - 0.7), max(1.0, radius - 0.7))


def paint_soft_shadow(painter: QPainter, rect: QRectF, radius: float,
                      spread: int = 3, alpha: Tuple[int, int] = (46, 16)) -> None:
    """叠两层柔和投影（越远越淡），替代单一的硬阴影。"""
    painter.setPen(Qt.PenStyle.NoPen)
    for i, (offset, a) in enumerate(zip(range(2, 2 + spread), alpha)):
        painter.setBrush(QColor(22, 42, 68, a))
        painter.drawRoundedRect(rect.translated(0, offset * 2.0 + 1), radius, radius)



def paint_contact_shadow(painter: QPainter, rect: QRectF, radius: float,
                         depth: float = 7.0, alpha: int = 78) -> None:
    """贴地接触阴影：紧贴底缘的一层窄影 + 向下扩散的柔影。

    和"整体偏移一圈"的普通投影不同，这里每层只向下偏移 1~6px 并逐层收窄，
    卡片本体盖住中央，只露出底边一圈 —— 物件才像"压在台面上"。
    """
    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    layers = ((1.0, 0.66), (2.2, 0.36), (4.0, 0.20), (6.4, 0.10))
    for i, (dy, a) in enumerate(layers):
        inset = 1.2 + i * 1.5
        c = QColor(17, 38, 64, int(alpha * a))
        painter.setBrush(c)
        painter.drawRoundedRect(
            QRectF(rect.left() + inset, rect.top() + dy,
                   rect.width() - inset * 2, rect.height()),
            radius, radius)
    painter.restore()


def paint_rim(painter: QPainter, rect: QRectF, radius: float,
              outer: str = LINE_200, outer_alpha: int = 190,
              outer_width: float = 1.0, inner_alpha: int = 205,
              inner_width: float = 1.4) -> None:
    """双描边：外圈一道深色收紧轮廓，内圈一道亮色模拟受光的切边。

    只靠白高光会糊；必须有"暗边 + 亮边"这一对，边缘才立得起来。
    """
    painter.save()
    painter.setBrush(Qt.BrushStyle.NoBrush)

    oc = QColor(outer)
    oc.setAlpha(outer_alpha)
    painter.setPen(QPen(oc, outer_width))
    painter.drawRoundedRect(rect, radius, radius)

    if inner_alpha > 0:
        ic = QColor(255, 255, 255, inner_alpha)
        painter.setPen(QPen(ic, inner_width))
        inner = rect.adjusted(1.05, 1.05, -1.05, -1.05)
        r2 = max(1.0, radius - 1.05)
        painter.drawRoundedRect(inner, r2, r2)
    painter.restore()


#: 等级文字色缓存（等级 -> 该用的字色），避免每帧重复计算亮度
INK_BY_LEVEL: Dict[str, QColor] = {lv: ink_on(LEVEL[lv]) for lv in LEVELS}
