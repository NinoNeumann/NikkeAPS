"""Read the local icon catalog and match its artwork to saved equipment panels."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import PurePosixPath
import re
from zipfile import BadZipFile, ZipFile

from ..data import EQUIPMENT_PANEL_BOX, equipment_panel_close
from ..paths import preview_directories
from .game_source import current_asset_library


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
    paths = batches if current_asset_library(root) else (root / ARCHIVE_NAME, *batches)
    for path in paths:
        try:
            groups = _read_archive(path, path.stat().st_mtime_ns)
        except OSError:
            continue
        if any(groups.values()):
            return groups
    return {}


def match_equipment_icon(choices, evidence):
    if not choices or not evidence or evidence.unequipped or not evidence.panel:
        return None
    try:
        revision = evidence.panel.stat().st_mtime_ns
        close = equipment_panel_close(evidence.metadata) or (1048, 92)
        return _match_panel(evidence.panel, revision, close, choices)
    except OSError:
        return None


@lru_cache(maxsize=96)
def _templates(icon):
    import cv2
    import numpy as np

    if not icon.png:
        return ()
    source = cv2.imdecode(np.frombuffer(icon.png, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    if source is None or source.ndim != 3 or source.shape[2] != 4:
        return ()
    prepared = []
    for size in range(66, 79, 2):
        resized = cv2.resize(source, (size, size), interpolation=cv2.INTER_AREA)
        mask = cv2.erode((resized[:, :, 3] > 220).astype(np.uint8), np.ones((3, 3), np.uint8))
        # Luminous badges and the level cover the left edge of the game tile.
        mask[:, :round(size * .29)] = 0
        if np.count_nonzero(mask) >= 100:
            gray = cv2.cvtColor(resized, cv2.COLOR_BGRA2GRAY)
            prepared.append((cv2.GaussianBlur(gray, (3, 3), 0), mask))
    return tuple(prepared)


@lru_cache(maxsize=256)
def _match_panel(path, _mtime, close, choices):
    import cv2
    import numpy as np

    data = path.read_bytes()
    if not data:
        return None
    panel = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    if panel is None:
        return None
    origin_x, origin_y, _, _ = EQUIPMENT_PANEL_BOX
    left, top = close[0] - origin_x - 198, close[1] - origin_y + 22
    height, width = panel.shape
    if not (0 <= left <= width - 94 and 0 <= top <= height - 94):
        return None
    sample = cv2.GaussianBlur(panel[top:top + 94, left:left + 94], (3, 3), 0)
    scores = []
    for icon in choices:
        best = -1.0
        for template, mask in _templates(icon):
            values = cv2.matchTemplate(sample, template, cv2.TM_CCOEFF_NORMED, mask=mask)
            finite = values[np.isfinite(values)]
            if finite.size:
                best = max(best, float(np.max(finite)))
        scores.append((best, icon))
    ranked = sorted(scores, key=lambda candidate: candidate[0], reverse=True)
    score, icon = ranked[0]
    runner_up = ranked[1][0] if len(ranked) > 1 else -1.0
    return icon if score >= .83 and score - runner_up >= .08 else None
