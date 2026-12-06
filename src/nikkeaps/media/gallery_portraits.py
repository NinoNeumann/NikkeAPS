"""Resolve gallery portraits from the supplied game asset index or portable copies."""
from dataclasses import dataclass
import json
from pathlib import Path, PureWindowsPath
import re
import unicodedata

from PIL import Image

from ..data import read_object
from ..paths import preview_directories
from .game_source import current_asset_library


ASSET_INDEX = "*/02_其他素材完整分类/角色静态图片索引.json"
PACKED_DIRECTORY = "gallery-portraits"
FAMILIES = ("icons-char-mi(hd)", "icons-char-si(hd)")
KNOWN_ALIASES = {"伊莱格boomandshock": "伊莱格boom与惊吓", "小美人鱼": "赛莲"}


def portrait_name_key(name):
    return "".join(c for c in unicodedata.normalize("NFKC", name).casefold() if c.isalnum())


@dataclass(frozen=True)
class GalleryPortrait:
    role_id: str
    name: str
    variant: str
    path: Path
    family: str


def indexed_portrait(row, directory):
    if not isinstance(row, dict):
        return None
    role_id, variant, family = row.get("id"), row.get("variant"), row.get("family")
    if (not isinstance(role_id, str) or not re.fullmatch(r"c\d+", role_id)
            or not isinstance(variant, str) or not re.fullmatch(r"\d+", variant)
            or family not in FAMILIES or row.get("type") != "Sprite"):
        return None
    relative = PureWindowsPath(str(row.get("file", "")))
    if relative.anchor or ".." in relative.parts or relative.suffix.lower() != ".png":
        return None
    path = directory.joinpath(*relative.parts)
    if not path.is_file():
        return None
    name = row.get("name")
    return GalleryPortrait(role_id, name if isinstance(name, str) else "", variant, path, family)


def gallery_portraits(root):
    packed = root / PACKED_DIRECTORY / "index.json"
    paths = [] if current_asset_library(root) else [packed]
    paths.extend(path for directory in preview_directories(root, "game_assets")
                 for path in sorted(directory.glob(ASSET_INDEX), reverse=True))
    for path in paths:
        try:
            index = read_object(path)
        except (OSError, ValueError):
            continue
        for rows in index.values():
            if isinstance(rows, list):
                for row in rows:
                    portrait = indexed_portrait(row, path.parent)
                    if portrait:
                        yield portrait


class GalleryArtwork:
    def __init__(self, root):
        self.by_asset = {}
        self.by_role = {}
        self.by_name = {}
        for art in gallery_portraits(root):
            self.by_asset.setdefault(art.path.name, art)
            variants = self.by_role.setdefault(art.role_id, {})
            variants.setdefault((art.variant, art.family), art.path)
            if art.name:
                self.by_name.setdefault(portrait_name_key(art.name), set()).add(art.role_id)

    def for_role(self, name, evidence):
        key = portrait_name_key(name)
        role_ids = self.by_name.get(key, set())
        if not role_ids:
            role_ids = self.by_name.get(KNOWN_ALIASES.get(key), set())
        asset, role_id = evidence.get("asset"), evidence.get("character_id")
        portrait = self.by_asset.get(asset) if isinstance(asset, str) else None
        if portrait and portrait.role_id == role_id:
            return portrait.path
        if not isinstance(role_id, str) or role_id not in self.by_role:
            role_id = next(iter(role_ids)) if len(role_ids) == 1 else None
        variants = self.by_role.get(role_id, {})
        if variants:
            first = min(variants, key=lambda key: (key[0] != "00", FAMILIES.index(key[1]), key[0]))
            return variants[first]
        return None


def pack_gallery_portraits(root, destination):
    assets = GalleryArtwork(root).by_asset.values()
    if not assets:
        return
    directory = destination / PACKED_DIRECTORY
    directory.mkdir(exist_ok=True)
    portraits = {}
    for art in assets:
        with Image.open(art.path) as source:
            image = source.convert("RGBA")
            image.thumbnail((256, 384), Image.Resampling.LANCZOS)
            image.save(directory / art.path.name, compress_level=5)
        portraits.setdefault(art.role_id, []).append({
            "id": art.role_id, "name": art.name, "variant": art.variant,
            "family": art.family, "type": "Sprite", "file": art.path.name,
        })
    (directory / "index.json").write_text(json.dumps(portraits, ensure_ascii=False), encoding="utf-8")
