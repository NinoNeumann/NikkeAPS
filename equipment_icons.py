"""Read the local equipment icon catalog without extracting its archive."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import PurePosixPath
import re
from zipfile import BadZipFile, ZipFile

from spine_assets import preview_directories


ARCHIVE_NAME = "装备图标_72张.zip"
CLASSES = {"attacker": "进攻", "defender": "守卫", "supporter": "辅助"}
SLOTS = {"head": "head", "body": "body", "arm": "arms", "leg": "feet"}
TIERS = ("t1", "t3", "t5", "t7", "t9_1", "t9_3")
ICON_NAME = re.compile(r"icn_equipment_(head|body|arm|leg)_(attacker|defender|supporter)_(t\d+(?:_\d+)?)\.png")


@dataclass(frozen=True)
class EquipmentIcon:
    name: str
    title: str
    png: bytes


@lru_cache(maxsize=2)
def _read_archive(path, _mtime):
    groups = {}
    try:
        with ZipFile(path) as archive:
            for entry in archive.infolist():
                name = PurePosixPath(entry.filename).name
                match = ICON_NAME.fullmatch(name)
                if match and entry.file_size <= 128 * 1024:
                    slot, role, tier = match.groups()
                    if tier in TIERS:
                        title = f"{CLASSES[role]} · {tier.upper()}"
                        groups[slot, role, tier] = EquipmentIcon(name, title, archive.read(entry))
    except (OSError, BadZipFile, RuntimeError):
        return {}
    return {slot: tuple(groups[part, role, tier] for role in CLASSES for tier in TIERS
                        if (part, role, tier) in groups) for part, slot in SLOTS.items()}


def equipment_icons(root):
    batches = (path for base in preview_directories(root, "game_assets")
               for path in sorted(base.glob(f"*/07_装备图标/{ARCHIVE_NAME}"), reverse=True))
    for path in (root / ARCHIVE_NAME, *batches):
        try:
            groups = _read_archive(path, path.stat().st_mtime_ns)
        except OSError:
            continue
        if any(groups.values()):
            return groups
    return {}
