# -*- coding: utf-8 -*-
"""data_manager.py —— 本地数据读写管理模块

职责：
1. 定义球员数据模型 Player，以及属性等级、等级配色等全局常量；
2. 读写 data/players.json（球员库）与 data/lineup.json（阵容配置）；
3. 管理头像文件：导入的图片会被复制到 data/avatars/ 下，
   避免用户移动/删除原始图片后卡面头像失效。
"""

from __future__ import annotations

import json
import shutil
import time
import uuid
import zipfile
from dataclasses import dataclass, field, asdict
from pathlib import Path, PurePosixPath
from typing import Dict, List, Tuple

# --------------------------------------------------------------------------- #
# 全局常量
# --------------------------------------------------------------------------- #

#: 六个属性等级，自高到低
LEVELS: List[str] = ["S", "A", "B", "C", "D", "E"]

#: 等级 -> 颜色（需求指定的固定配色）
LEVEL_COLORS: Dict[str, str] = {
    "S": "#c1272d",   # 深红
    "A": "#f39c12",   # 橙
    "B": "#f1c40f",   # 金黄
    "C": "#2ecc71",   # 绿
    "D": "#3498db",   # 蓝
    "E": "#7f8c8d",   # 灰
}

LEVEL_RANK: Dict[str, int] = {lv: i for i, lv in enumerate(LEVELS)}  # S=0 ... E=5

#: 等级的数值分（S=6 … E=1），用于计算球员综合评分
LEVEL_SCORE: Dict[str, int] = {"S": 6, "A": 5, "B": 4, "C": 3, "D": 2, "E": 1}

#: 球员固定 6 项属性（键 -> 中文名）
STAT_KEYS: List[str] = ["speed", "shooting", "passing", "dribbling", "defense", "physical"]
STAT_LABELS: Dict[str, str] = {
    "speed": "速度",
    "shooting": "射门",
    "passing": "传球",
    "dribbling": "盘带",
    "defense": "防守",
    "physical": "身体",
}

#: 场上位置（用于筛选、排序与下拉框）
POSITIONS: List[str] = ["门将", "后卫", "中场", "前锋"]

#: 阵容模式
MODE_11 = "11"
MODE_5 = "5"
MODE_NAMES = {MODE_11: "十一人制", MODE_5: "五人制"}


# --------------------------------------------------------------------------- #
# 阵型定义（竖版球场，进攻方向朝上）
#   x = 球场宽度方向（0 左 → 1 右）
#   y = 球场长度方向（0 上 = 对方球门 → 1 下 = 我方球门）
# 每个阵型的 slots 为 (位置代码, 中文名, x, y) 列表
# --------------------------------------------------------------------------- #

Slot = Tuple[str, str, float, float]

_RATIO_11 = 68.0 / 105.0
_RATIO_5 = 20.0 / 40.0

_SLOTS_433: List[Slot] = [
    ("GK",  "门将",   0.500, 0.858),
    ("LB",  "左后卫", 0.125, 0.745),
    ("LCB", "中后卫", 0.375, 0.770),
    ("RCB", "中后卫", 0.625, 0.770),
    ("RB",  "右后卫", 0.875, 0.745),
    ("LCM", "左中场", 0.190, 0.545),
    ("CM",  "中前卫", 0.500, 0.565),
    ("RCM", "右中场", 0.810, 0.545),
    ("LW",  "左边锋", 0.175, 0.318),
    ("ST",  "中锋",   0.500, 0.278),
    ("RW",  "右边锋", 0.825, 0.318),
]

_SLOTS_4231: List[Slot] = [
    ("GK",  "门将",   0.500, 0.858),
    ("LB",  "左后卫", 0.125, 0.745),
    ("LCB", "中后卫", 0.375, 0.770),
    ("RCB", "中后卫", 0.625, 0.770),
    ("RB",  "右后卫", 0.875, 0.745),
    ("LDM", "左后腰", 0.340, 0.585),
    ("RDM", "右后腰", 0.660, 0.585),
    ("LAM", "左前腰", 0.175, 0.420),
    ("CAM", "前腰",   0.500, 0.430),
    ("RAM", "右前腰", 0.825, 0.420),
    ("ST",  "中锋",   0.500, 0.245),
]

_SLOTS_442: List[Slot] = [
    ("GK",  "门将",   0.500, 0.858),
    ("LB",  "左后卫", 0.125, 0.745),
    ("LCB", "中后卫", 0.375, 0.770),
    ("RCB", "中后卫", 0.625, 0.770),
    ("RB",  "右后卫", 0.875, 0.745),
    ("LM",  "左前卫", 0.120, 0.545),
    ("LCM", "左中场", 0.375, 0.575),
    ("RCM", "右中场", 0.625, 0.575),
    ("RM",  "右前卫", 0.880, 0.545),
    ("LST", "左前锋", 0.375, 0.290),
    ("RST", "右前锋", 0.625, 0.290),
]

_SLOTS_4141: List[Slot] = [
    ("GK",  "门将",   0.500, 0.858),
    ("LB",  "左后卫", 0.125, 0.745),
    ("LCB", "中后卫", 0.375, 0.770),
    ("RCB", "中后卫", 0.625, 0.770),
    ("RB",  "右后卫", 0.875, 0.745),
    ("CDM", "后腰",   0.500, 0.640),
    ("LM",  "左前卫", 0.115, 0.455),
    ("LCM", "左中场", 0.375, 0.470),
    ("RCM", "右中场", 0.625, 0.470),
    ("RM",  "右前卫", 0.885, 0.455),
    ("ST",  "中锋",   0.500, 0.215),
]

_SLOTS_352: List[Slot] = [
    ("GK",  "门将",   0.500, 0.858),
    ("LCB", "左中卫", 0.280, 0.780),
    ("CB",  "中卫",   0.500, 0.795),
    ("RCB", "右中卫", 0.720, 0.780),
    ("LWB", "左翼卫", 0.095, 0.585),
    ("LCM", "左中场", 0.340, 0.560),
    ("CM",  "中前卫", 0.500, 0.590),
    ("RCM", "右中场", 0.660, 0.560),
    ("RWB", "右翼卫", 0.905, 0.585),
    ("LST", "左前锋", 0.370, 0.270),
    ("RST", "右前锋", 0.630, 0.270),
]

_SLOTS_343: List[Slot] = [
    ("GK",  "门将",   0.500, 0.858),
    ("LCB", "左中卫", 0.280, 0.780),
    ("CB",  "中卫",   0.500, 0.795),
    ("RCB", "右中卫", 0.720, 0.780),
    ("LWB", "左翼卫", 0.095, 0.550),
    ("LCM", "左中场", 0.380, 0.570),
    ("RCM", "右中场", 0.620, 0.570),
    ("RWB", "右翼卫", 0.905, 0.550),
    ("LW",  "左边锋", 0.180, 0.320),
    ("ST",  "中锋",   0.500, 0.265),
    ("RW",  "右边锋", 0.820, 0.320),
]

_SLOTS_5_211: List[Slot] = [
    ("GK", "门将",   0.500, 0.830),
    ("LD", "左后卫", 0.285, 0.635),
    ("RD", "右后卫", 0.715, 0.635),
    ("CM", "中场",   0.500, 0.415),
    ("ST", "前锋",   0.500, 0.155),
]

_SLOTS_5_121: List[Slot] = [
    ("GK", "门将",   0.500, 0.830),
    ("CB", "后卫",   0.500, 0.640),
    ("LM", "左中场", 0.255, 0.455),
    ("RM", "右中场", 0.745, 0.455),
    ("ST", "前锋",   0.500, 0.180),
]

_SLOTS_5_22: List[Slot] = [
    ("GK",  "门将",   0.500, 0.830),
    ("LD",  "左后卫", 0.285, 0.640),
    ("RD",  "右后卫", 0.715, 0.640),
    ("LFW", "左前锋", 0.300, 0.330),
    ("RFW", "右前锋", 0.700, 0.330),
]

_SLOTS_5_112: List[Slot] = [
    ("GK",  "门将",   0.500, 0.830),
    ("CB",  "后卫",   0.500, 0.655),
    ("CM",  "中场",   0.500, 0.480),
    ("LST", "左前锋", 0.330, 0.230),
    ("RST", "右前锋", 0.670, 0.230),
]


def _formation(name: str, slots: List[Slot], ratio: float,
               len_m: float, wid_m: float) -> Dict:
    """组装一个阵型定义。"""
    return {"name": name, "slots": slots, "ratio": ratio,
            "len_m": len_m, "wid_m": wid_m}


#: mode -> {阵型名: 阵型定义}
FORMATIONS: Dict[str, Dict[str, Dict]] = {
    MODE_11: {
        "4-3-3":  _formation("4-3-3 阵型",  _SLOTS_433,  _RATIO_11, 105.0, 68.0),
        "4-2-3-1": _formation("4-2-3-1 阵型", _SLOTS_4231, _RATIO_11, 105.0, 68.0),
        "4-4-2":  _formation("4-4-2 阵型",  _SLOTS_442,  _RATIO_11, 105.0, 68.0),
        "4-1-4-1": _formation("4-1-4-1 阵型", _SLOTS_4141, _RATIO_11, 105.0, 68.0),
        "3-5-2":  _formation("3-5-2 阵型",  _SLOTS_352,  _RATIO_11, 105.0, 68.0),
        "3-4-3":  _formation("3-4-3 阵型",  _SLOTS_343,  _RATIO_11, 105.0, 68.0),
    },
    MODE_5: {
        "2-1-1": _formation("2-1-1 阵型", _SLOTS_5_211, _RATIO_5, 40.0, 20.0),
        "1-2-1": _formation("1-2-1 阵型", _SLOTS_5_121, _RATIO_5, 40.0, 20.0),
        "2-2":   _formation("2-2 阵型",   _SLOTS_5_22,  _RATIO_5, 40.0, 20.0),
        "1-1-2": _formation("1-1-2 阵型", _SLOTS_5_112, _RATIO_5, 40.0, 20.0),
    },
}

#: 每种模式的默认阵型
FORMATION_DEFAULT: Dict[str, str] = {MODE_11: "4-3-3", MODE_5: "2-1-1"}


def formation_names(mode: str) -> List[str]:
    """返回某模式下全部可选阵型名（按定义顺序）。"""
    return list(FORMATIONS.get(mode, {}).keys())


def empty_stats() -> Dict[str, str]:
    """返回一份全 E 的属性字典。"""
    return {k: "E" for k in STAT_KEYS}


def normalize_stats(raw: Dict[str, str]) -> Dict[str, str]:
    """把外部读入的属性字典规整为合法值，非法/缺失一律回退到 E。"""
    result: Dict[str, str] = {}
    for key in STAT_KEYS:
        value = str((raw or {}).get(key, "E")).strip().upper()
        result[key] = value if value in LEVELS else "E"
    return result


# --------------------------------------------------------------------------- #
# 数据模型
# --------------------------------------------------------------------------- #

@dataclass
class Player:
    """一名球员。

    attributes:
        id       —— 唯一标识（uuid 片段），用于阵容引用
        name     —— 姓名
        number   —— 球衣号码 1~99
        position —— 场上位置（门将/后卫/中场/前锋）
        stats    —— 6 项属性等级字典，如 {"speed": "A", ...}
        avatar   —— 头像相对 data/ 目录的路径，如 "avatars/xxx.png"，空表示无头像
    """

    id: str
    name: str
    number: int
    position: str
    stats: Dict[str, str] = field(default_factory=empty_stats)
    avatar: str = ""
    #: 特殊能力（一行自由文本，直接显示在卡面上，如"左脚弧线任意球"）
    special: str = ""
    #: 注解 / 备注（多行自由文本，显示在 tooltip，方便记录球探报告、伤病等）
    note: str = ""

    # -------- 便捷方法 -------- #
    def level_of(self, stat_key: str) -> str:
        """取某项属性的等级，缺省为 E。"""
        return self.stats.get(stat_key, "E")

    def color_of(self, stat_key: str) -> str:
        """取某项属性对应的颜色十六进制值。"""
        return LEVEL_COLORS[self.level_of(stat_key)]

    def overall_level(self) -> str:
        """综合等级：6 项属性的平均值（而非最好的一项），决定卡面主色。

        每个等级折算成 1~6 分（E=1 … S=6），取平均后四舍五入回等级：
        门将的防守 S 不再单独把整张卡染红，整体均衡的球员才会拿到高分。
        """
        return self.rating_level()

    def overall_score(self) -> float:
        """综合评分（1.0 ~ 6.0）：六项属性分值的平均值，保留一位小数。"""
        total = sum(LEVEL_SCORE.get(self.level_of(k), 1) for k in STAT_KEYS)
        return round(total / len(STAT_KEYS), 1)

    def rating_level(self) -> str:
        """综合评分映射回的展示等级（S/A/B/C/D/E），用于卡面配色。"""
        score = self.overall_score()
        idx = min(len(LEVELS) - 1, max(0, int(6.5 - score)))  # 6.0→0(S) … 1.0→5(E)
        return LEVELS[idx]

    def rating_color(self) -> str:
        """综合等级对应的色值。"""
        return LEVEL_COLORS[self.rating_level()]

    # -------- 序列化 -------- #
    def to_dict(self) -> Dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict) -> "Player":
        """从 JSON 字典重建对象，对缺失字段做容错。"""
        return cls(
            id=str(data.get("id") or uuid.uuid4().hex[:10]),
            name=str(data.get("name", "未知球员")),
            number=max(0, min(99, int(data.get("number", 0) or 0))),
            position=str(data.get("position", "中场")),
            stats=normalize_stats(data.get("stats", {})),
            avatar=str(data.get("avatar", "") or ""),
            special=str(data.get("special", "") or "").strip(),
            note=str(data.get("note", "") or "").strip(),
        )


# --------------------------------------------------------------------------- #
# 首次运行时的示例球员（无头像，仅用于让程序打开即可体验）
# --------------------------------------------------------------------------- #

_SEED_PLAYERS = [
    ("赵启明", 1,  "门将", {"speed": "C", "shooting": "E", "passing": "B", "dribbling": "E", "defense": "A", "physical": "B"}),
    ("周子昂", 12, "门将", {"speed": "D", "shooting": "E", "passing": "C", "dribbling": "E", "defense": "B", "physical": "A"}),
    ("林浩然", 2,  "后卫", {"speed": "A", "shooting": "D", "passing": "B", "dribbling": "B", "defense": "A", "physical": "B"}),
    ("陈岳",   4,  "后卫", {"speed": "C", "shooting": "E", "passing": "C", "dribbling": "D", "defense": "S", "physical": "A"}),
    ("许铭泽", 5,  "后卫", {"speed": "B", "shooting": "D", "passing": "B", "dribbling": "C", "defense": "A", "physical": "A"}),
    ("高远",   22, "后卫", {"speed": "A", "shooting": "C", "passing": "A", "dribbling": "B", "defense": "B", "physical": "C"}),
    ("宋亦然", 6,  "中场", {"speed": "B", "shooting": "B", "passing": "S", "dribbling": "A", "defense": "B", "physical": "C"}),
    ("杜衡",   8,  "中场", {"speed": "C", "shooting": "B", "passing": "A", "dribbling": "B", "defense": "A", "physical": "B"}),
    ("韩沐",   10, "中场", {"speed": "A", "shooting": "A", "passing": "A", "dribbling": "S", "defense": "D", "physical": "C"}),
    ("程锐",   7,  "前锋", {"speed": "S", "shooting": "A", "passing": "B", "dribbling": "A", "defense": "E", "physical": "C"}),
    ("秦朗",   9,  "前锋", {"speed": "A", "shooting": "S", "passing": "C", "dribbling": "B", "defense": "E", "physical": "A"}),
    ("白弋",   11, "前锋", {"speed": "A", "shooting": "A", "passing": "B", "dribbling": "A", "defense": "D", "physical": "D"}),
]

#: 示例球员的特殊能力（pid 后缀 -> 文本），让首次打开就能看到卡面上的能力标签
_SEED_SPECIALS = {
    "seed00": "门线反应快",
    "seed02": "边路一条龙",
    "seed03": "禁区铲抢精准",
    "seed05": "后场长传调度",
    "seed06": "直塞穿透",
    "seed08": "小范围盘带摆脱",
    "seed09": "左脚内切爆杆",
    "seed10": "抢点嗅觉",
}


# --------------------------------------------------------------------------- #
# 数据管理器
# --------------------------------------------------------------------------- #

class DataManager:
    """负责所有本地持久化工作（JSON + 头像文件）。

    数据目录结构::

        data/
          players.json     # 球员库
          lineup.json      # 阵容配置（两种模式各一份）
          avatars/         # 头像副本
    """

    def __init__(self, data_dir: str | Path):
        self.data_dir = Path(data_dir)
        self.players_file = self.data_dir / "players.json"
        self.lineup_file = self.data_dir / "lineup.json"
        self.avatar_dir = self.data_dir / "avatars"

        self.players: Dict[str, Player] = {}
        #: 阵容：mode -> 阵型名 -> {位置代码: 球员 id}（每种阵型各存一套，切换阵型不会丢布置）
        self.lineups: Dict[str, Dict[str, Dict[str, str]]] = {
            MODE_11: {name: {} for name in FORMATIONS[MODE_11]},
            MODE_5: {name: {} for name in FORMATIONS[MODE_5]},
        }
        #: 每种模式当前选中的阵型
        self.formations: Dict[str, str] = dict(FORMATION_DEFAULT)
        #: 上次使用的模式
        self.mode: str = MODE_11

    # ------------------------------------------------------------------ #
    # 加载 / 保存
    # ------------------------------------------------------------------ #
    def load(self) -> None:
        """启动时加载全部本地数据（文件不存在则创建示例数据）。"""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._load_players()
        self._load_lineup()

    def _load_players(self) -> None:
        self.players = {}
        if not self.players_file.exists():
            # 首次运行：写入示例球员，保证界面不为空
            for i, (name, number, position, stats) in enumerate(_SEED_PLAYERS):
                pid = f"seed{i:02d}"
                self.players[pid] = Player(pid, name, number, position,
                                           normalize_stats(stats),
                                           special=_SEED_SPECIALS.get(pid, ""))
            self.save_players()
            return

        try:
            raw = json.loads(self.players_file.read_text(encoding="utf-8"))
            items = raw.get("players", []) if isinstance(raw, dict) else raw
            for item in items:
                player = Player.from_dict(item)
                self.players[player.id] = player
        except (json.JSONDecodeError, OSError, TypeError, ValueError) as exc:
            print(f"[DataManager] 读取球员数据失败，已使用空数据: {exc}")
            self.players = {}

    def _load_lineup(self) -> None:
        """读取阵容配置；兼容旧版（只有一套扁平 {slot: pid}）的文件格式。"""
        self.lineups = {MODE_11: {name: {} for name in FORMATIONS[MODE_11]},
                        MODE_5: {name: {} for name in FORMATIONS[MODE_5]}}
        self.formations = dict(FORMATION_DEFAULT)
        if not self.lineup_file.exists():
            self.save_lineup()
            return
        try:
            raw = json.loads(self.lineup_file.read_text(encoding="utf-8"))
            mode = raw.get("mode", MODE_11)
            self.mode = mode if mode in (MODE_11, MODE_5) else MODE_11

            # 当前阵型（旧版文件没有该字段，回落到默认阵型）
            for key in (MODE_11, MODE_5):
                name = str((raw.get("formations") or {}).get(key, ""))
                if name in FORMATIONS[key]:
                    self.formations[key] = name

            for key in (MODE_11, MODE_5):
                data = raw.get("lineups", {}).get(key, {})
                if not isinstance(data, dict):
                    continue
                # 旧版格式：{"GK": "seed00", "LB": "seed02", ...}
                if data and all(isinstance(v, str) for v in data.values()):
                    default_name = self.formations[key]
                    self.lineups[key][default_name] = {
                        slot: pid for slot, pid in data.items() if pid in self.players
                    }
                    continue
                # 新版格式：{"4-3-3": {"GK": "seed00"}, ...}
                for name, slots in data.items():
                    if name not in FORMATIONS[key] or not isinstance(slots, dict):
                        continue
                    self.lineups[key][name] = {
                        slot: pid for slot, pid in slots.items() if pid in self.players
                    }
        except (json.JSONDecodeError, OSError, TypeError, ValueError) as exc:
            print(f"[DataManager] 读取阵容失败，已重置: {exc}")

    def save_players(self) -> None:
        """球员库写盘（按号码升序，便于阅读与版本对比）。"""
        payload = {
            "version": 1,
            "players": [p.to_dict() for p in sorted(self.players.values(), key=lambda p: (p.number, p.name))],
        }
        self._write_json(self.players_file, payload)

    def save_lineup(self) -> None:
        """阵容配置写盘（含每种模式当前阵型）。"""
        payload = {"version": 2, "mode": self.mode,
                   "formations": self.formations, "lineups": self.lineups}
        self._write_json(self.lineup_file, payload)

    @staticmethod
    def _write_json(path: Path, payload) -> None:
        """原子式写入 JSON（先写临时文件再替换，避免中途崩溃损坏数据）。"""
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)

    # ------------------------------------------------------------------ #
    # 球员增删改
    # ------------------------------------------------------------------ #
    def add_player(self, name: str, number: int, position: str,
                   stats: Dict[str, str], avatar_source: str = "",
                   special: str = "", note: str = "") -> Player:
        """新增球员；avatar_source 为本地图片路径时会被复制进 data/avatars。"""
        pid = uuid.uuid4().hex[:10]
        player = Player(pid, name, number, position, normalize_stats(stats),
                        special=(special or "").strip(), note=(note or "").strip())
        if avatar_source:
            player.avatar = self.import_avatar(pid, avatar_source)
        self.players[pid] = player
        self.save_players()
        return player

    def update_player(self, pid: str, name: str, number: int, position: str,
                      stats: Dict[str, str], avatar_source: str = "",
                      special: str = "", note: str = "") -> Player | None:
        """编辑球员；avatar_source 非空时替换头像。"""
        player = self.players.get(pid)
        if player is None:
            return None
        player.name = name
        player.number = number
        player.position = position
        player.stats = normalize_stats(stats)
        player.special = (special or "").strip()
        player.note = (note or "").strip()
        if avatar_source:
            player.avatar = self.import_avatar(pid, avatar_source)
        self.save_players()
        return player

    def delete_player(self, pid: str) -> None:
        """删除球员，同时清理其在所有阵容中的引用与头像文件。"""
        player = self.players.pop(pid, None)
        if player is None:
            return
        self.remove_from_lineups(pid)
        if player.avatar:
            path = self.data_dir / player.avatar
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        self.save_players()
        self.save_lineup()

    def remove_from_lineups(self, pid: str) -> None:
        """从所有模式、所有阵型的阵容中移除某位球员。"""
        for by_formation in self.lineups.values():
            for lineup in by_formation.values():
                for slot, value in list(lineup.items()):
                    if value == pid:
                        del lineup[slot]

    def number_in_use(self, number: int, exclude_pid: str = "") -> bool:
        """号码是否已被其他球员占用。"""
        return any(p.number == number and p.id != exclude_pid for p in self.players.values())

    # ------------------------------------------------------------------ #
    # 头像
    # ------------------------------------------------------------------ #
    def import_avatar(self, pid: str, src_path: str) -> str:
        """把外部图片复制到 data/avatars/，返回相对路径；失败返回空串。"""
        src = Path(src_path)
        if not src.exists() or not src.is_file():
            return ""
        self.avatar_dir.mkdir(parents=True, exist_ok=True)
        # 删除该球员的旧头像，避免残留
        for old in self.avatar_dir.glob(f"{pid}_*"):
            try:
                old.unlink()
            except OSError:
                pass
        ext = src.suffix.lower()
        if ext not in (".png", ".jpg", ".jpeg"):
            ext = ".png"
        filename = f"{pid}_{uuid.uuid4().hex[:8]}{ext}"
        try:
            shutil.copyfile(src, self.avatar_dir / filename)
        except OSError as exc:
            print(f"[DataManager] 复制头像失败: {exc}")
            return ""
        return f"avatars/{filename}"

    def avatar_abs(self, player: Player) -> str:
        """把相对头像路径解析为绝对路径；不存在则返回空串。"""
        if not player.avatar:
            return ""
        path = Path(player.avatar)
        if not path.is_absolute():
            path = self.data_dir / path
        return str(path) if path.exists() else ""

    # ------------------------------------------------------------------ #
    # 阵容 / 阵型
    # ------------------------------------------------------------------ #
    def current_lineup(self, mode: str = "") -> Dict[str, str]:
        """取某模式当前阵型下的阵容字典（返回的是内部引用，改动后需 save_lineup）。"""
        mode = mode if mode in (MODE_11, MODE_5) else self.mode
        name = self.formations.get(mode, FORMATION_DEFAULT[mode])
        return self.lineups[mode].setdefault(name, {})

    def set_lineup(self, mode: str, lineup: Dict[str, str], formation: str = "") -> None:
        """更新某个模式（某个阵型）的阵容并落盘。"""
        name = formation or self.formations.get(mode, FORMATION_DEFAULT.get(mode, ""))
        self.lineups[mode][name] = dict(lineup)
        if formation:
            self.formations[mode] = formation
        self.save_lineup()

    def switch_formation(self, mode: str, name: str) -> Dict[str, str]:
        """切换某模式的阵型，返回切换后的阵容字典。

        目标阵型此前已有布置则直接恢复它；若为空，则把旧阵型里"位置代码相同"的
        球员（GK→GK、LB→LB 等）平移过来，其余位置留空。
        """
        if name not in FORMATIONS.get(mode, {}):
            return self.current_lineup(mode)
        old_name = self.formations.get(mode, FORMATION_DEFAULT[mode])
        old_lineup = self.lineups[mode].get(old_name, {})
        target = self.lineups[mode].setdefault(name, {})

        if not target:
            valid_codes = {slot[0] for slot in FORMATIONS[mode][name]["slots"]}
            target.update({code: pid for code, pid in old_lineup.items()
                           if code in valid_codes and pid in self.players})

        self.formations[mode] = name
        self.save_lineup()
        return target

    # ------------------------------------------------------------------ #
    # 整库导入 / 导出（zip 备份，连头像图片一起打包）
    # ------------------------------------------------------------------ #
    def export_bundle(self, target: str | Path) -> Dict:
        """把球员库 + 两种阵容 + 全部头像打包成一个 zip。

        返回统计 {"players": n, "avatars": n, "slots": n, "path": str}。
        """
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        self.save_players()
        self.save_lineup()

        avatars = 0
        tmp = target.with_name(target.name + ".part")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(self.players_file, "players.json")
            zf.write(self.lineup_file, "lineup.json")
            if self.avatar_dir.exists():
                for f in sorted(self.avatar_dir.iterdir()):
                    if f.is_file():
                        zf.write(f, f"avatars/{f.name}")
                        avatars += 1
            meta = {
                "app": "FC SQUAD",
                "kind": "full-backup",
                "version": 1,
                "exported_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "players": len(self.players),
                "avatars": avatars,
            }
            zf.writestr("meta.json", json.dumps(meta, ensure_ascii=False, indent=2))
        tmp.replace(target)

        return {
            "players": len(self.players),
            "avatars": avatars,
            "slots": sum(len(slots) for by_formation in self.lineups.values()
                         for slots in by_formation.values()),
            "path": str(target),
        }

    def import_bundle(self, source: str | Path) -> Dict:
        """从备份恢复数据（支持本软件导出的 .zip 整库包，或单独的 players.json）。

        恢复前会把当前数据自动存到 data/_before_import_时间戳/，可随时回滚。
        返回 {"players": n, "avatars": n, "backup_dir": str}。
        """
        source = Path(source)
        if not source.exists():
            raise ValueError("文件不存在")

        suffix = source.suffix.lower()
        avatar_blobs: Dict[str, bytes] = {}
        lineup_raw: Dict | None = None

        if suffix == ".zip":
            with zipfile.ZipFile(source) as zf:
                names = [n for n in zf.namelist() if not n.endswith("/")]
                # 防 zip slip：拒绝绝对路径与 ".."
                for n in names:
                    p = PurePosixPath(n)
                    if p.is_absolute() or ".." in p.parts:
                        raise ValueError("备份包内含非法路径，已中止导入")
                if "players.json" not in names:
                    raise ValueError("备份包里没有 players.json，不是有效的备份")
                raw = json.loads(zf.read("players.json").decode("utf-8"))
                if "lineup.json" in names:
                    lineup_raw = json.loads(zf.read("lineup.json").decode("utf-8"))
                for n in names:
                    if n.startswith("avatars/"):
                        avatar_blobs[PurePosixPath(n).name] = zf.read(n)
        elif suffix == ".json":
            raw = json.loads(source.read_text(encoding="utf-8"))
        else:
            raise ValueError("只支持 .zip 整库备份或 .json 球员库文件")

        items = raw.get("players", []) if isinstance(raw, dict) else raw
        if not isinstance(items, list) or not items:
            raise ValueError("备份中的球员数据为空或格式不正确")
        parsed = [Player.from_dict(i) for i in items if isinstance(i, dict)]
        if not parsed:
            raise ValueError("备份中没有可识别的球员记录")

        # 1) 先把当前数据整体备份
        self.data_dir.mkdir(parents=True, exist_ok=True)
        backup_dir = self.data_dir / ("_before_import_" + time.strftime("%Y%m%d_%H%M%S"))
        backup_dir.mkdir(parents=True, exist_ok=True)
        for f in (self.players_file, self.lineup_file):
            if f.exists():
                shutil.copy2(f, backup_dir / f.name)
        if self.avatar_dir.exists():
            shutil.copytree(self.avatar_dir, backup_dir / "avatars", dirs_exist_ok=True)

        # 2) 重建头像目录（旧头像一律清掉，避免与新数据混在一起）
        shutil.rmtree(self.avatar_dir, ignore_errors=True)
        self.avatar_dir.mkdir(parents=True, exist_ok=True)
        for name, blob in avatar_blobs.items():
            try:
                (self.avatar_dir / name).write_bytes(blob)
            except OSError as exc:
                print(f"[DataManager] 写入头像失败 {name}: {exc}")

        # 3) 写入 JSON 并重新加载
        self._write_json(self.players_file,
                         {"version": 1, "players": [p.to_dict() for p in sorted(parsed, key=lambda x: (x.number, x.name))]})
        if lineup_raw is not None:
            self._write_json(self.lineup_file, lineup_raw)
        self.load()

        return {"players": len(self.players), "avatars": len(avatar_blobs),
                "backup_dir": str(backup_dir)}
