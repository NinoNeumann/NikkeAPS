"""Load verified skill and collectible icons from the local extract."""

import json
from functools import lru_cache
from pathlib import PureWindowsPath
import re

from ..paths import preview_directories


ICON_LIBRARY = "01_收藏品与角色技能图标"
SKILL_INDEX = "技能1与技能2对应表.json"
COLLECTIBLE_ART = {
    "午睡指挥官娃娃": "mi_favoriteitem_sr_00.png",
    "咖啡指挥官娃娃": "mi_favoriteitem_smg_00.png",
    "战斗指挥官娃娃": "si_favoriteitem_sg_00.png",
    "料理指挥官娃娃": "si_favoriteitem_ar_00.png",
    "购物指挥官娃娃": "si_favoriteitem_mg_00.png",
    "运动指挥官娃娃": "si_favoriteitem_rl_00.png",
}


def _role_key(role):
    return re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", role).casefold()


@lru_cache(maxsize=4)
def _mapping(path, _revision):
    try:
        entries = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    if not isinstance(entries, list):
        return {}
    result = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        role = entry.get("characterName")
        role_id = entry.get("characterId")
        if not isinstance(role, str) or not isinstance(role_id, str) or not re.fullmatch(r"c\d+", role_id):
            continue
        icons = {}
        skills = entry.get("skills")
        for item in skills if isinstance(skills, list) else ():
            if not isinstance(item, dict) or item.get("slot") not in (1, 2):
                continue
            relative = PureWindowsPath(str(item.get("file", "")))
            if relative.anchor or ".." in relative.parts or relative.suffix.lower() != ".png":
                continue
            icon = path.parent.joinpath(*relative.parts)
            if icon.is_file():
                icons[f"skill{item['slot']}"] = icon
        bursts = sorted((path.parent / "05_角色技能图标").glob(f"{role_id}_*/icn_skill_{role_id}_ult.png"))
        if len(bursts) == 1:
            icons["burst"] = bursts[0]
        key = _role_key(role)
        if key:
            result[key] = icons if key not in result else {}
    return result


def character_skill_icons(root, role):
    key = _role_key(role)
    for base in preview_directories(root, "game_assets"):
        for path in sorted(base.glob(f"*/{ICON_LIBRARY}/{SKILL_INDEX}"), reverse=True):
            try:
                icons = _mapping(path, path.stat().st_mtime_ns).get(key)
            except OSError:
                continue
            if icons:
                return icons
    return {}


def character_collectible_icon(root, name, *, role="", rarity=None):
    if rarity == "SSR":
        return treasure_icon(root, role)
    filename = COLLECTIBLE_ART.get(_role_key(name).removesuffix("限量版"))
    if filename:
        for base in preview_directories(root, "game_assets"):
            libraries = sorted(base.glob(f"*/{ICON_LIBRARY}/01_收藏品玩偶"), reverse=True)
            for library in libraries:
                matches = tuple(library.rglob(filename))
                if len(matches) == 1:
                    return matches[0]
    return None


def treasure_icon(root, role):
    key = _role_key(role)
    for base in preview_directories(root, "game_assets"):
        libraries = sorted(base.glob(f"*/{ICON_LIBRARY}/02_角色珍藏品/小图标"), reverse=True)
        for library in libraries:
            matches = []
            for path in library.glob("c*_*/si_favoriteitem_c*_00.png"):
                role_id, _, character = path.parent.name.partition("_")
                if _role_key(character) == key and path.stem == f"si_favoriteitem_{role_id}_00":
                    matches.append(path)
            if len(matches) == 1:
                return matches[0]
    return None
