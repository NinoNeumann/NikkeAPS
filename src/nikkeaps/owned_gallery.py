"""Join owned-roster records with collectible, skill and portrait evidence."""
from dataclasses import dataclass
from pathlib import Path

from .data import read_object, roster_folders


@dataclass(frozen=True)
class OwnedRole:
    name: str
    portrait: Path | None
    skills: str
    collection: str
    collection_group: str


def read_gallery(batch, artwork):
    records = read_object(batch / "records.json")
    folders = roster_folders(batch, records)
    for name in records:
        matches = folders.get(name, ())
        evidence, progress = {}, {}
        if len(matches) == 1:
            folder = matches[0]
            for filename, target in (("头像身份.json", evidence), ("角色养成.json", progress)):
                try:
                    target.update(read_object(folder / filename))
                except (OSError, ValueError):
                    continue
        portrait = artwork.for_role(name, evidence)
        if portrait is None and len(matches) == 1:
            fallback = matches[0] / "列表卡片.png"
            portrait = fallback if fallback.is_file() else None
        collectible = progress.get("collectible")
        group, description = collection_summary(collectible if isinstance(collectible, dict) else {})
        levels = progress.get("skills")
        skills = []
        for slot in ("skill1", "skill2", "burst"):
            level = levels.get(slot) if isinstance(levels, dict) else None
            skills.append(str(level) if type(level) is int and 1 <= level <= 10 else "—")
        yield OwnedRole(name, portrait, "技能 " + " / ".join(skills), description, group)


def collection_summary(collectible):
    if collectible.get("state") == "not_equipped":
        return "empty", "收藏品未装备"
    rarity = collectible.get("rarity")
    if rarity in ("R", "SR", "SSR"):
        group = "treasure" if rarity == "SSR" else "doll"
        title = "珍藏品" if rarity == "SSR" else f"{rarity} 收藏品"
        level = collectible.get("level")
        stage = f" · 第 {level} 阶段" if type(level) is int and level >= 0 else ""
        return group, title + stage
    return "unknown", "收藏品待确认"
