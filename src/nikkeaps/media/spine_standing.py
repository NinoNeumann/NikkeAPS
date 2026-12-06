"""Index the local standing library by verified game names, costumes and variants."""

from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path, PureWindowsPath
import re

from ..paths import preview_directories
from .game_source import resolve_character_id


STANDING_LIBRARY = "11_角色待机与皮肤"
BATTLE_LIBRARY = "12_角色战斗预览"
NAME_INDEX = "10_角色与Spine名称对应"


@dataclass(frozen=True)
class StandingTake:
    folder: Path
    standard: bool = False
    animations: tuple[str, ...] = ()


@dataclass(frozen=True)
class Costume:
    code: str
    title: str
    takes: tuple[StandingTake, ...]


def standing_libraries(root, library=STANDING_LIBRARY):
    return tuple(path for base in preview_directories(root, "game_assets")
                 for path in sorted(base.glob(f"*/{library}"), reverse=True) if path.is_dir())


def _entries(data):
    return tuple(row for row in data if isinstance(row, dict)) if isinstance(data, list) else ()


def _rows(path):
    try:
        return _entries(json.loads(path.read_text(encoding="utf-8-sig")))
    except (OSError, ValueError):
        return ()


def _signature(path):
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return None


@lru_cache(maxsize=4)
def _read_catalog(library, _signatures):
    previews = {}
    for item in _rows(library.parent / "09_Spine预览" / "characters.json"):
        origin = PureWindowsPath(str(item.get("folder", "")))
        if origin.parent.name == library.name:
            previews[origin.name] = tuple(action["name"] for action in _entries(item.get("animations"))
                                          if isinstance(action.get("name"), str))

    groups = defaultdict(dict)
    for item in _rows(library / "资源映射.json"):
        role_id = item.get("characterIdFromCatalog")
        costume = item.get("skinVariantFromCatalog")
        if not isinstance(role_id, str) or not re.fullmatch(r"c\d+", role_id):
            continue
        if not isinstance(costume, str) or not re.fullmatch(r"\d+", costume):
            continue
        name = PureWindowsPath(str(item.get("directory", ""))).name
        if not re.fullmatch(rf"{role_id}_{costume}__[0-9a-f]+", name):
            continue
        folder = library / name
        if not folder.is_dir():
            continue
        standard = any("HostDatapackLoadURL" in str(source.get("catalog_key", ""))
                       for source in _entries(item.get("sources")))
        groups[(role_id, costume)][name] = StandingTake(folder, standard, previews.get(name, ()))

    costumes_by_id = defaultdict(list)
    for (role_id, costume), takes in groups.items():
        ordered = tuple(sorted(takes.values(), key=lambda take: (not take.standard, take.folder.name)))
        costumes_by_id[role_id].append((costume, ordered))

    by_role = {}
    roles = _rows(library.parent / NAME_INDEX / "角色编号对应.json")
    for role in roles:
        role_id = role.get("characterId")
        if role_id not in costumes_by_id:
            continue
        labels = {item["variant"]: item["label"] for item in _entries(role.get("variants"))
                  if isinstance(item.get("variant"), str) and isinstance(item.get("label"), str)}
        by_role[role_id] = tuple(
            Costume(code, labels.get(code) or ("默认外观" if code == "00" else f"装扮 {code}"), takes)
            for code, takes in sorted(costumes_by_id[role_id])
        )
    return by_role, roles


def standing_costumes(root, role, *, battle=False):
    for library in standing_libraries(root, BATTLE_LIBRARY if battle else STANDING_LIBRARY):
        files = (library / "资源映射.json",
                 library.parent / NAME_INDEX / "角色编号对应.json",
                 library.parent / "09_Spine预览" / "characters.json")
        by_role, roles = _read_catalog(library, tuple(map(_signature, files)))
        role_id = resolve_character_id(roles, role)
        if role_id in by_role:
            return by_role[role_id]
    return ()
