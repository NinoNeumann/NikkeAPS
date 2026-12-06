"""Build the desktop's asset indexes from a selected local game installation."""
from collections import Counter, defaultdict
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile

from ..data import read_object
from .character_icons import ICON_LIBRARY, SKILL_INDEX
from .equipment_icons import ARCHIVE_NAME, ICON_NAME, TIERS
from .game_source import (
    ANIMATIONS, ICONS, PORTRAITS, Bundle, bundle_signature, cache_bundles, catalog_keys,
    character_names, current_asset_library, game_asset_settings, object_stem, resource_cache,
    runtime_directory, skill_references, write_json,
)
from .spine_assets import load_asset
from .spine_standing import BATTLE_LIBRARY, NAME_INDEX, STANDING_LIBRARY


PORTRAIT = re.compile(r"(mi|si)_(c\d+)_(\d+)(?:_[a-z])?")
TREASURE = re.compile(r"si_favoriteitem_(c\d+)_00")
DOLL = re.compile(r"(?:mi|si)_favoriteitem_(?:ar|smg|sg|sr|mg|rl)_00")
BURST = re.compile(r"icn_skill_(c\d+)_ult")
CONTROLS = {"icn_stand", "icn_battle", "icn_viewmode"}
PORTRAIT_INDEX = "02_其他素材完整分类"
ANIMATION_DIRS = {"standing": STANDING_LIBRARY, "battle": BATTLE_LIBRARY}
SPINE_PART = re.compile(r"(?P<stem>c\d+[a-z0-9_]*?)\.(?P<kind>skel|atlas)(?:\.bytes|\.txt)?$")
STATIC_COUNTS = {
    PORTRAIT_INDEX: ("角色头像",),
    "07_装备图标": ("装备图标",),
    ICON_LIBRARY: ("技能图标", "收藏品及珍藏品"),
    "05_通用图标": ("角色界面图标",),
}


def safe_name(name):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", name).strip()


def chunks(values, size):
    for offset in range(0, len(values), size):
        yield values[offset:offset + size]


@contextmanager
def readable_bundles(bundles, decoder, work, issues):
    plain = [(asset, asset.path) for asset in bundles if not asset.protected]
    protected = [asset for asset in bundles if asset.protected]
    if not protected:
        yield plain
        return
    if not decoder:
        issues["需要本机转换器"] += len(protected)
        yield plain
        return
    with TemporaryDirectory(prefix="bundles-", dir=work) as scratch:
        source = Path(scratch) / "input"
        target = Path(scratch) / "output"
        source.mkdir()
        target.mkdir()
        for asset in protected:
            shutil.copyfile(asset.path, source / (asset.digest + ".bundle"))
        try:
            subprocess.run(
                [str(decoder), "d", "-i", str(source), "-o", str(target)],
                cwd=decoder.parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                timeout=120, check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            issues["本机转换器运行失败"] += len(protected)
            yield plain
            return
        for asset in protected:
            output = target / (asset.digest + ".bundle")
            try:
                with output.open("rb") as stream:
                    valid = stream.read(7) == b"UnityFS"
            except OSError:
                valid = False
            if valid:
                plain.append((asset, output))
            else:
                issues["转换后缺少可读资源包"] += 1
        yield plain


def unity_objects(path):
    import UnityPy
    from UnityPy.helpers import TypeTreeHelper

    TypeTreeHelper.read_typetree_boost = None
    return UnityPy.load(path.read_bytes()).objects


def record_parse_error(issues, label, bundle, error):
    if not issues[label]:
        print(f"{label} · {bundle.family}：{type(error).__name__}: {error}", flush=True)
    issues[label] += 1


def sprites(objects, predicate):
    # Prefer the actual sprite and fall back to an equally named texture.
    selected = defaultdict(list)
    for obj in objects:
        if obj.type.name not in ("Sprite", "Texture2D"):
            continue
        name = object_stem(obj.peek_name())
        if predicate(name):
            selected[name].append(obj)
    yielded, last_error = False, None
    for name, choices in selected.items():
        for obj in sorted(choices, key=lambda item: item.type.name != "Sprite"):
            try:
                image = obj.read().image
                if image.width > 0 and image.height > 0:
                    yielded = True
                    yield name, image
                    break
            except (ValueError, RuntimeError, OSError, AttributeError) as error:
                last_error = error
    if not yielded and last_error:
        raise RuntimeError(str(last_error)) from last_error


class StaticAssets:
    def __init__(self, destination, names):
        self.root = destination
        self.names = names
        self.skills = skill_references()
        self.skill_names = {name for item in self.skills.values() for name in item["icons"]}
        self.images = {}
        self.gear = {}
        self.written = defaultdict(set)

    def save_png(self, image, path):
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            image.save(path, compress_level=3)

    def collect(self, bundle, objects):
        family = bundle.family
        if family in PORTRAITS:
            self.portraits(bundle, objects)
        elif family == "icons-equip(hd)":
            for name, image in sprites(objects, lambda name: bool(ICON_NAME.fullmatch(name + ".png"))):
                if any(name.endswith("_" + tier) for tier in TIERS):
                    path = self.root / "07_装备图标" / (name + ".png")
                    self.save_png(image, path)
                    self.gear[name] = path
        elif family == "icons-skill(hd)":
            for name, image in sprites(objects, lambda name: name in self.skill_names or bool(BURST.fullmatch(name))):
                burst = BURST.fullmatch(name)
                role = self.names.get(burst[1]) if burst else None
                if burst and not role:
                    continue
                group = "05_角色技能图标" if burst else "图标"
                parent = self.root / ICON_LIBRARY / group
                if burst:
                    parent /= f'{burst[1]}_{safe_name(role["gameName"])}'
                path = parent / (name + ".png")
                self.save_png(image, path)
                self.written["技能图标"].add(name)
        elif family == "icons-favoriteitem(hd)":
            for name, image in sprites(objects, lambda name: bool(DOLL.fullmatch(name) or TREASURE.fullmatch(name))):
                treasure = TREASURE.fullmatch(name)
                role = self.names.get(treasure[1]) if treasure else None
                if treasure and not role:
                    continue
                folder = ("02_角色珍藏品/小图标/" + treasure[1] + "_" + safe_name(role["gameName"])
                          if treasure else "01_收藏品玩偶")
                path = self.root / ICON_LIBRARY / folder / (name + ".png")
                self.save_png(image, path)
                self.written["收藏品及珍藏品"].add(name)
        elif family == "controls":
            parent = self.root / "05_通用图标" / "atlas_character_detail_res"
            for name, image in sprites(objects, CONTROLS.__contains__):
                self.save_png(image, parent / (name + ".png"))
                self.written["角色界面图标"].add(name)

    def portraits(self, bundle, objects):
        if bundle.family == "icons-char-full(hd)":
            return
        for name, image in sprites(objects, lambda name: bool(PORTRAIT.fullmatch(name))):
            _, role, variant = PORTRAIT.fullmatch(name).groups()
            record = self.names.get(role)
            if record is None:
                continue
            key = bundle.family, role, variant, name
            if key in self.images:
                continue
            part = ("01_角色静态图片", bundle.family, bundle.digest, "可用单图", name + ".png")
            path = self.root / PORTRAIT_INDEX / Path(*part)
            image.thumbnail((310, 420))
            self.save_png(image, path)
            self.images[key] = {"id": role, "name": record["gameName"], "variant": variant,
                                "family": bundle.family, "file": Path(*part).as_posix(), "type": "Sprite"}

    def finish(self, reused=()):
        if PORTRAIT_INDEX not in reused:
            write_json(self.root / PORTRAIT_INDEX / "角色静态图片索引.json", {"导入": list(self.images.values())})
        write_json(self.root / NAME_INDEX / "角色编号对应.json", list(self.names.values()))
        if self.gear:
            with ZipFile(self.root / "07_装备图标" / ARCHIVE_NAME, "w") as archive:
                for _, path in sorted(self.gear.items()):
                    archive.write(path, path.name)
        if ICON_LIBRARY not in reused:
            self.write_skill_index()
        counts = {name: len(items) for name, items in self.written.items()}
        counts.update({"角色头像": len(self.images), "装备图标": len(self.gear)})
        return counts

    def write_skill_index(self):
        parent = self.root / ICON_LIBRARY
        rows = []
        for role_id, role in self.names.items():
            verified = self.skills.get(role_id)
            names = [role["gameName"], *role["searchAliases"]]
            slots = []
            if verified and verified["name"].casefold() in {name.casefold() for name in names}:
                for slot, icon in enumerate(verified["icons"], 1):
                    relative = f"图标/{icon}.png"
                    if (parent / relative).is_file():
                        slots.append({"slot": slot, "file": relative})
            if slots or f"icn_skill_{role_id}_ult" in self.written["技能图标"]:
                rows.append({"characterId": role_id, "characterName": role["gameName"], "skills": slots})
        write_json(parent / SKILL_INDEX, rows)


def stored_bundles(path, runtime):
    for row in read_object(path).get("bundles", []):
        file = (runtime / row["path"]).resolve()
        if file.is_relative_to(runtime) and file.is_file():
            yield Bundle(row["digest"], row["family"], row["key"], file, row["protected"])


def static_group(bundle):
    if bundle.family in PORTRAITS:
        return PORTRAIT_INDEX
    if bundle.family == "icons-equip(hd)":
        return "07_装备图标"
    if bundle.family == "controls":
        return "05_通用图标"
    return ICON_LIBRARY


def reuse_assets(source, previous, signature, destination):
    copied = {}
    if source is not None and not previous.get("异常"):
        for group, revision in signature.items():
            folder = source / "current" / group
            if previous.get("静态资源版本", {}).get(group) == revision and folder.is_dir():
                shutil.copytree(folder, destination / group)
                copied[group] = {key: previous["素材"][key] for key in STATIC_COUNTS[group]
                                 if key in previous["素材"]}
    return copied


def import_library(app, game, decoder, progress=print):
    runtime = runtime_directory(game)
    progress("正在核对 Unity 资源清单和本机缓存…")
    entries = catalog_keys(game)
    bundles = list(cache_bundles(runtime / "cache", entries))
    if not bundles:
        raise ValueError("找到了资源清单，未找到与之对应的本机缓存。请核对游戏是否已更新。")
    signature = bundle_signature(runtime, bundles, decoder)
    cache = resource_cache(app)
    previous_library = current_asset_library(app)
    previous = read_object(previous_library.parent / "report.json") if previous_library else {}
    settings = {"game": str(game), "decoder": str(decoder or ""), "library": signature}
    for candidate in dict.fromkeys((previous_library.parent if previous_library else None, cache / signature)):
        if candidate is None:
            continue
        report = read_object(candidate / "report.json")
        if report.get("资源版本") == signature and set(report.get("异常", {})) <= {"需要本机转换器"}:
            write_json(cache / "settings.json", dict(settings, library=candidate.name))
            return report
    version = uuid4().hex[:24] if (cache / signature).exists() else signature
    target = cache / version
    settings["library"] = version
    names = character_names(runtime)
    issues = Counter()
    prioritized = sorted(bundles, key=lambda item: (item.protected, "icons-char-mi" in item.family,
                                                     item.family, "/hostuc" in item.key.lower(), item.digest))
    available = {}
    for item in prioritized:
        available.setdefault(item.digest, item)
    static = [item for item in available.values()
              if (item.family in ICONS or item.family in PORTRAITS) and item.family != "icons-char-full(hd)"]
    groups = defaultdict(list)
    for item in static:
        groups[static_group(item)].append(item)
    revisions = {group: bundle_signature(runtime, items, decoder) for group, items in groups.items()}
    cache.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=cache, prefix="import-") as temporary:
        staging = Path(temporary) / version
        staging.mkdir()
        destination = staging / "game_assets" / "current"
        copied = reuse_assets(previous_library, previous, revisions, destination)
        images = StaticAssets(destination, names)
        changed = [item for item in static if static_group(item) not in copied]
        for start, group in enumerate(chunks(changed, 24)):
            progress(f"正在整理头像和图标 · {min((start + 1) * 24, len(changed))}/{len(changed)} 个候选包")
            with readable_bundles(group, decoder, staging, issues) as loaded:
                for bundle, file in loaded:
                    try:
                        images.collect(bundle, unity_objects(file))
                    except (OSError, ValueError, RuntimeError, AttributeError, KeyError) as error:
                        record_parse_error(issues, "无法解析素材包", bundle, error)
        progress("正在保存素材索引…")
        counts = images.finish(copied)
        for counts_from_cache in copied.values():
            counts.update(counts_from_cache)
        saved = [dict(digest=item.digest, family=item.family, key=item.key,
                      path=item.path.relative_to(runtime).as_posix(), protected=item.protected)
                 for item in available.values() if item.family in ANIMATIONS]
        write_json(staging / "bundles.json", {"bundles": saved})
        covered = Counter(ANIMATIONS[item["family"]] for item in saved)
        protected = sum(item["protected"] for item in saved)
        report = {"素材": counts, "异常": dict(issues), "已缓存站立候选包": covered["standing"],
                  "已缓存战斗候选包": covered["battle"], "其中需要转换器": protected,
                  "本机已识别角色": len(names), "资源版本": signature, "静态资源版本": revisions}
        write_json(staging / "report.json", report)
        staging.replace(target)
    write_json(cache / "settings.json", settings)
    return report


def spine_parts(objects, role_id):
    texts = defaultdict(dict)
    textures = defaultdict(list)
    for obj in objects:
        if obj.type.name == "TextAsset":
            name = str(obj.peek_name()).lower()
            match = SPINE_PART.fullmatch(name)
            if match and match["stem"].startswith(role_id + "_"):
                raw = obj.read().m_Script
                texts[match["stem"]][match["kind"]] = (
                    raw.encode("utf-8", errors="surrogateescape") if isinstance(raw, str) else bytes(raw)
                )
        elif obj.type.name == "Texture2D":
            textures[object_stem(obj.peek_name())].append(obj)
    return texts, textures


def atlas_images(atlas):
    for block in re.split(r"\n[ \t]*\n", atlas.decode("utf-8-sig").strip()):
        page = block.splitlines()[0].strip()
        if re.fullmatch(r"[\w.-]+\.png", page, re.I):
            yield page


def animation_costume(bundle):
    key = bundle.key.lower().replace("\\", "/")
    costume = re.search(r"/c\d+/(\d+)(?:_|/)", key)
    return costume[1] if costume else ""


def import_spine_package(bundle, file, destination, battle_action=""):
    texts, textures = spine_parts(unity_objects(file), bundle.character_id)
    costume = animation_costume(bundle)
    if not costume:
        return []
    rows = []
    for stem, parts in sorted(texts.items()):
        if "skel" not in parts or "atlas" not in parts:
            continue
        action = next((tag for tag in ("aim", "cover") if f"_{tag}_" in stem), "")
        if battle_action and (action != battle_action or "skillcut" in stem):
            continue
        pages = tuple(atlas_images(parts["atlas"]))
        if not pages or any(len(textures[object_stem(page)]) != 1 for page in pages):
            continue
        signature = sha256(parts["skel"] + parts["atlas"] + bundle.digest.encode()).hexdigest()[:16]
        name = f"{bundle.character_id}_{costume}__{signature}"
        folder = destination / name
        if not folder.is_dir():
            with TemporaryDirectory(dir=destination, prefix="spine-") as temp:
                staged = Path(temp) / name
                staged.mkdir()
                (staged / (stem + ".skel")).write_bytes(parts["skel"])
                (staged / (stem + ".atlas")).write_bytes(parts["atlas"])
                for page in pages:
                    image = textures[object_stem(page)][0].read().image
                    image.save(staged / page, compress_level=2)
                load_asset(staged)
                staged.replace(folder)
        rows.append({"directory": name, "characterIdFromCatalog": bundle.character_id,
                     "skinVariantFromCatalog": costume, "sources": [{"catalog_key": bundle.key}]})
    return rows


def import_role_spine(app, role, pose, progress=print):
    settings = game_asset_settings(app)
    library = current_asset_library(app)
    if not library or pose not in ANIMATION_DIRS:
        raise ValueError("请先在「素材导入」选择并读取游戏目录。")
    runtime = runtime_directory(Path(settings["game"]))
    decoder = Path(settings["decoder"]) if settings.get("decoder") else None
    destination = library / "current" / ANIMATION_DIRS[pose]
    destination.mkdir(parents=True, exist_ok=True)
    records = library / "current" / NAME_INDEX / "角色编号对应.json"
    names = json.loads(records.read_text(encoding="utf-8"))
    key = role.strip().casefold()
    exact = [item for item in names if item["gameName"].casefold() == key]
    if not exact:
        exact = [item for item in names if key in {alias.casefold() for alias in item["searchAliases"]}]
    if len(exact) != 1:
        return {"已导入": 0, "状态": "角色编号未核验"}
    role_id = exact[0]["characterId"]
    manifest = destination / "资源映射.json"
    existing = json.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else []
    bundles = [asset for asset in stored_bundles(library.parent / "bundles.json", runtime)
               if ANIMATIONS.get(asset.family) == pose and asset.character_id == role_id]
    if not bundles:
        return {"已导入": 0, "状态": "游戏本机未缓存该姿态"}
    aim_costumes = {animation_costume(bundle) for bundle in bundles
                    if re.search(r"[/\\]aim(?:_|\.)", bundle.key, re.I)}
    progress(f"正在读取 {role} 的 Spine 素材…")
    entries = []
    issues = Counter()
    for group in chunks(bundles, 24):
        progress(f"正在核对 {role} 的骨骼、图集和贴图…")
        with readable_bundles(group, decoder, library.parent, issues) as loaded:
            for bundle, file in loaded:
                action = ""
                if pose == "battle":
                    action = "aim" if animation_costume(bundle) in aim_costumes else "cover"
                try:
                    entries.extend(import_spine_package(bundle, file, destination, action))
                except (OSError, ValueError, RuntimeError, AttributeError, KeyError) as error:
                    record_parse_error(issues, "骨骼或图集无法验证", bundle, error)
    if entries:
        progress("正在保存角色动画索引…")
        all_entries = {row["directory"]: row for row in [*existing, *entries]}
        write_json(manifest, list(all_entries.values()))
    state = "已导入" if entries else "、".join(issues) or "缓存中没有配套的骨骼、图集和贴图"
    return {"已导入": len(entries), "状态": state, "异常": dict(issues)}
