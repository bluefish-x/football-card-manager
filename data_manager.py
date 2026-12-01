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
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Dict, List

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

    # -------- 便捷方法 -------- #
    def level_of(self, stat_key: str) -> str:
        """取某项属性的等级，缺省为 E。"""
        return self.stats.get(stat_key, "E")

    def color_of(self, stat_key: str) -> str:
        """取某项属性对应的颜色十六进制值。"""
        return LEVEL_COLORS[self.level_of(stat_key)]

    def overall_level(self) -> str:
        """综合等级：取 6 项属性中最好的那一档，用于卡片顶部装饰色。"""
        best = min(LEVEL_RANK[self.level_of(k)] for k in STAT_KEYS)
        return LEVELS[best]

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
        #: 阵容：mode -> {位置代码: 球员 id}
        self.lineups: Dict[str, Dict[str, str]] = {MODE_11: {}, MODE_5: {}}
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
        if not self.players_file.exists():
            # 首次运行：写入示例球员，保证界面不为空
            for i, (name, number, position, stats) in enumerate(_SEED_PLAYERS):
                pid = f"seed{i:02d}"
                self.players[pid] = Player(pid, name, number, position, normalize_stats(stats))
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
        self.lineups = {MODE_11: {}, MODE_5: {}}
        if not self.lineup_file.exists():
            self.save_lineup()
            return
        try:
            raw = json.loads(self.lineup_file.read_text(encoding="utf-8"))
            mode = raw.get("mode", MODE_11)
            self.mode = mode if mode in (MODE_11, MODE_5) else MODE_11
            for key in (MODE_11, MODE_5):
                data = raw.get("lineups", {}).get(key, {})
                # 只保留仍存在于球员库中的引用
                self.lineups[key] = {
                    slot: pid for slot, pid in data.items() if pid in self.players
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
        """阵容配置写盘。"""
        payload = {"version": 1, "mode": self.mode, "lineups": self.lineups}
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
                   stats: Dict[str, str], avatar_source: str = "") -> Player:
        """新增球员；avatar_source 为本地图片路径时会被复制进 data/avatars。"""
        pid = uuid.uuid4().hex[:10]
        player = Player(pid, name, number, position, normalize_stats(stats))
        if avatar_source:
            player.avatar = self.import_avatar(pid, avatar_source)
        self.players[pid] = player
        self.save_players()
        return player

    def update_player(self, pid: str, name: str, number: int, position: str,
                      stats: Dict[str, str], avatar_source: str = "") -> Player | None:
        """编辑球员；avatar_source 非空时替换头像。"""
        player = self.players.get(pid)
        if player is None:
            return None
        player.name = name
        player.number = number
        player.position = position
        player.stats = normalize_stats(stats)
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
        """从所有模式的阵容中移除某位球员。"""
        for lineup in self.lineups.values():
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
    # 阵容
    # ------------------------------------------------------------------ #
    def set_lineup(self, mode: str, lineup: Dict[str, str]) -> None:
        """更新某个模式的阵容并落盘。"""
        self.lineups[mode] = dict(lineup)
        self.save_lineup()
