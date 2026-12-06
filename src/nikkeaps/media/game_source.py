"""Locate assets in the installed WeGame client without writing to it."""
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import sqlite3
import unicodedata
from uuid import uuid4

from ..data import read_object
from ..paths import PACKAGE_ROOT


PORTRAITS = frozenset(("icons-char-mi(hd)", "icons-char-si(hd)", "icons-char-full(hd)"))
ICONS = frozenset(("icons-equip(hd)", "icons-skill(hd)", "icons-favoriteitem(hd)", "controls"))
ANIMATIONS = {
    "spinestandingcharactergroup(hd)": "standing",
    "spinecombatcharactergroup(hd)": "battle",
}
BUNDLE_KEY = re.compile(r"_(?P<digest>[0-9a-f]{32})\.bundle$", re.I)
CATALOG_PATH = Path("AppData/LocalLow/com_tencent/胜利女神：新的希望/com.unity.addressables")
SOURCE_REVISION = 2


@dataclass(frozen=True)
class Bundle:
    digest: str
    family: str
    key: str
    path: Path
    protected: bool

    @property
    def character_id(self):
        return next((part for part in self.key.lower().replace("\\", "/").split("/")
                     if re.fullmatch(r"c\d+", part)), "")


def runtime_directory(game):
    game = game.resolve()
    data = game / "nikke_Data" / "runtime_data"
    if not (game / "nikke.exe").is_file() or not (data / "cache").is_dir():
        raise ValueError("请选择包含 nikke.exe 和 nikke_Data 的国服 WeGame 安装目录。")
    return data


def resource_cache(app):
    return app / "cache" / "game-import"


def game_asset_settings(app):
    try:
        return read_object(resource_cache(app) / "settings.json")
    except (OSError, ValueError):
        return {}


def current_asset_library(app):
    version = game_asset_settings(app).get("library")
    if isinstance(version, str) and re.fullmatch(r"[0-9a-f]{24}", version):
        library = resource_cache(app) / version / "game_assets"
        if library.is_dir():
            return library
    return None


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f".{uuid4().hex}.tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


def catalog_keys(game, account_catalog=None):
    if account_catalog is None:
        account_catalog = Path.home() / CATALOG_PATH
    built_in = game / "nikke_Data" / "StreamingAssets" / "aa"
    documents = [*built_in.glob("*.json"), *account_catalog.glob("*.json")]
    entries = {}
    for document in documents:
        try:
            keys = read_object(document).get("m_InternalIds", ())
        except (OSError, ValueError):
            continue
        if not isinstance(keys, list):
            continue
        for key in keys:
            if not isinstance(key, str) or not (match := BUNDLE_KEY.search(key)):
                continue
            relative = key.split("}", 1)[-1].lstrip("/\\").replace("\\", "/")
            family = relative.lower().partition("_assets")[0]
            if family == "icon-spriteatlas(hd)" and "_assets_atlas_character_detail_res_" in relative.lower():
                family = "controls"
            if family in PORTRAITS or family in ICONS or family in ANIMATIONS:
                entries[match["digest"].lower()] = (family, key)
    if not entries:
        raise ValueError("没有找到可识别的本地 Unity 资源清单。请确认国服客户端已完成首次更新。")
    return entries


def cache_bundles(cache, entries):
    """Use cache folder hints and verify the format before opening a candidate."""
    root = cache.resolve()
    for bucket in cache.iterdir():
        if not bucket.is_dir():
            continue
        for item in bucket.iterdir():
            digest = bucket.name
            if digest in entries and item.is_dir():
                candidate = item / "__data"
            elif item.name in entries and item.is_file():
                digest, candidate = item.name, item
            else:
                continue
            try:
                if not candidate.resolve().is_relative_to(root):
                    continue
                with candidate.open("rb") as file:
                    magic = file.read(7)
            except OSError:
                continue
            if magic == b"UnityFS" or magic.startswith(b"NKAB"):
                yield Bundle(digest, *entries[digest], candidate, magic.startswith(b"NKAB"))


def character_names(runtime):
    texts = runtime / "saus" / "saus" / "lss"

    def rows(filename, query):
        file = texts / (filename + ".lss")
        if not file.is_file():
            raise ValueError(f"客户端缺少角色文本表 {file.name}。")
        with sqlite3.connect(file.resolve().as_uri() + "?mode=ro", uri=True) as database:
            return database.execute(query).fetchall()

    aliases = defaultdict(set)
    for alias, number in rows("CharacterSearchTable_zh-CN", "select Alias, ResourceId from Aliases"):
        if isinstance(alias, str) and isinstance(number, int):
            aliases[number].add(alias)
    locale = dict(rows("Locale_Character", "select Key, [zh-CN] from Locale_Character"))
    costumes = defaultdict(list)
    for key, title in rows("Locale_CharacterCostume", "select Key, [zh-CN] from Locale_CharacterCostume"):
        match = re.fullmatch(r"(\d+)_(\d+)_costume_name", str(key))
        if match and isinstance(title, str) and title:
            costumes[int(match[1])].append({"variant": match[2], "label": title})
    result = {}
    for number, names in aliases.items():
        display = locale.get(f"{number}_name")
        if isinstance(display, str) and display.casefold() in {name.casefold() for name in names}:
            role = f"c{number:03d}"
            result[role] = {"characterId": role, "gameName": display, "searchAliases": sorted(names),
                            "variants": costumes[number]}
    if not result:
        raise ValueError("客户端文本表没有可核验的角色编号。")
    return result


def role_name_key(name):
    return "".join(char for char in unicodedata.normalize("NFKC", name).casefold() if char.isalnum())


def resolve_character_id(rows, role):
    """Resolve an exact or uniquely normalized name against the full character index."""
    exact = role.strip().casefold()
    key = role_name_key(role)
    if not key:
        return None
    titles, aliases, normalized = set(), set(), set()
    for row in rows:
        role_id = row.get("characterId")
        if not isinstance(role_id, str) or not re.fullmatch(r"c\d+", role_id):
            continue
        if exact == role_id:
            return role_id
        title = row.get("gameName")
        names = row.get("searchAliases")
        names = [name for name in names if isinstance(name, str)] if isinstance(names, list) else []
        if exact in {name.strip().casefold() for name in names}:
            aliases.add(role_id)
        if isinstance(title, str):
            if exact == title.strip().casefold():
                titles.add(role_id)
            names.append(title)
        if key in {role_name_key(name) for name in names}:
            normalized.add(role_id)
    matches = titles or aliases or normalized
    return next(iter(matches)) if len(matches) == 1 else None


def bundle_signature(root, bundles, decoder):
    digest = sha256(f"{SOURCE_REVISION}:{root}:{decoder}".encode())
    if decoder is not None:
        stat = decoder.stat()
        digest.update(f"{stat.st_size}:{stat.st_mtime_ns}".encode())
    for bundle in sorted(bundles, key=lambda value: (value.digest, value.path)):
        stat = bundle.path.stat()
        digest.update(f"{bundle.key}:{bundle.path}:{stat.st_size}:{stat.st_mtime_ns}".encode())
    for file in sorted((root / "saus" / "saus" / "lss").glob("*.lss")):
        stat = file.stat()
        digest.update(f"{file.name}:{stat.st_size}:{stat.st_mtime_ns}".encode())
    return digest.hexdigest()[:24]


def object_stem(value):
    return PurePosixPath(str(value).replace("\\", "/")).stem.lower()


def skill_references():
    return read_object(PACKAGE_ROOT / "resources" / "game" / "skill-icons.json")
