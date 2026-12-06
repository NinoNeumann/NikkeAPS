"""Read settings and saved batches without loading the OCR runtime."""
from dataclasses import dataclass
import json
from pathlib import Path
import re


SLOTS = {"head": "头部", "body": "躯干", "arms": "手臂", "feet": "腿部"}
LABELS = {
    "优越": "优越代码伤害", "攻击": "攻击力", "装弹": "最大装弹数",
    "暴伤": "暴击伤害", "暴率": "暴击率", "蓄速": "蓄力速度",
    "蓄伤": "蓄力伤害", "命中": "命中率", "防御": "防御力",
}
WORKBOOK = "NIKKE练度统计-自动采集.xlsx"
BATCH_NAME = re.compile(r"\d{8}-\d{6}(?:-\d{6})?")
EQUIPMENT_PANEL_BOX = (704, 48, 1092, 743)


@dataclass(frozen=True)
class EquipmentEvidence:
    tile: Path | None
    panel: Path | None
    metadata: dict

    @property
    def level(self):
        value = self.metadata.get("equipment_level")
        return value if type(value) is int and 0 <= value <= 99 else None

    @property
    def unequipped(self):
        return self.metadata.get("kind") == "unequipped"


def read_object(path: Path):
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"{path.name} 的格式无效，应为 JSON 对象。")
    return value


def absolute_path(root: Path, value: str):
    return (root / Path(value).expanduser()).resolve()


def find_batches(roots):
    batches = set()
    for root in roots:
        if not root.is_dir():
            continue
        for path in root.iterdir():
            if (BATCH_NAME.fullmatch(path.name) and path.is_dir()
                    and any((path / name).is_file() for name in ("records.json", "完成情况.json"))):
                batches.add(path.resolve())
    return sorted(batches, key=lambda path: (path.name, str(path)), reverse=True)


def role_folders(batch, role):
    if batch is None or not role:
        return ()
    folders = []
    try:
        for path in batch.iterdir():
            prefix, separator, name = path.name.partition("-")
            if separator and prefix.isascii() and prefix.isdigit() and name == role and path.is_dir():
                folders.append(path)
    except OSError:
        return ()
    return tuple(folders)


def roster_folders(batch, records):
    folders = {}
    for path in batch.iterdir():
        order, separator, name = path.name.partition("-")
        if separator and order.isascii() and order.isdigit() and name in records and path.is_dir():
            folders.setdefault(name, []).append(path)
    return folders


def character_progress(batch, role):
    folders = role_folders(batch, role)
    if len(folders) == 1:
        try:
            return read_object(folders[0] / "角色养成.json")
        except (OSError, ValueError):
            pass
    return {}


def equipment_media(batch, role):
    """Find each slot's evidence in just one matching role directory."""
    folders = role_folders(batch, role)
    try:
        media = {}
        for slot in SLOTS:
            matches = []
            for folder in folders:
                tile, panel = folder / f"{slot}-icon.png", folder / f"{slot}.png"
                tile = tile if tile.is_file() else None
                panel = panel if panel.is_file() else None
                metadata = folder / f"{slot}.json"
                if tile or panel or metadata.is_file():
                    matches.append((tile, panel, metadata))
            if len(matches) == 1:
                tile, panel, metadata = matches[0]
                try:
                    details = read_object(metadata)
                except (OSError, ValueError):
                    details = {}
                media[slot] = EquipmentEvidence(tile, panel, details)
        return media
    except OSError:
        return {}


def equipment_panel_close(metadata):
    point = metadata.get("close")
    if isinstance(point, list) and len(point) == 2 and all(type(value) is int for value in point):
        return tuple(point)
    return None


def batch_summary(report, records):
    collected = len(report.get("已采集", records))
    if not report:
        return f"已采集 {collected} 位 · 暂无完成报告"
    return (f"已采集 {collected} 位 · 未采集 {len(report.get('未采集', []))} 位"
            f" · 待核对 {len(report.get('待核对', []))} 项")
