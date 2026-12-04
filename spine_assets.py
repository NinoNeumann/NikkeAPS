"""Resolve one local Spine asset and its version-matched runtime."""

from dataclasses import dataclass
from pathlib import Path
import re

from desktop_data import read_object


STANDING = "standing"
BATTLE = "battle"
POSE_NAMES = {STANDING: "站立", BATTLE: "战斗"}
STANDING_TAGS = ("fb", "fullbody", "standing", "stand", "lobby")
IDLE_ACTIONS = ("stand_idle", "standing_idle", "lobby_idle", "fb_idle", "idle", "idle_loop", "cover_idle", "aim_idle")
ROLE_IDS = {"拉毗": "c010"}
SUPPORTED_VERSIONS = {"4.0", "4.1"}


@dataclass(frozen=True)
class SpineAsset:
    folder: Path
    skeleton: Path
    atlas: Path
    pages: dict[str, Path]
    version: str
    premultiplied_alpha: bool
    animations: tuple[str, ...]

    @property
    def idle(self):
        by_name = {name.casefold(): name for name in self.animations}
        return next((by_name[name] for name in IDLE_ACTIONS if name in by_name), "")


def load_asset(folder):
    folder = folder.resolve()
    skeletons = sorted(folder.glob("*.skel"))
    if len(skeletons) != 1:
        raise ValueError("请选择只包含一份 .skel 的 Spine 角色目录。")
    skeleton = skeletons[0]
    atlas = skeleton.with_suffix(".atlas")
    if not atlas.is_file():
        raise ValueError(f"缺少配套图集：{atlas.name}")
    with skeleton.open("rb") as stream:
        match = re.search(rb"(\d+\.\d+)\.\d+", stream.read(64))
    version = match[1].decode("ascii") if match else ""
    if version not in SUPPORTED_VERSIONS:
        raise ValueError("预览目前只支持 Spine 4.0 和 4.1 的二进制骨骼。")

    # Pages begin a block in the atlas; region names are inside the block.
    pages = {}
    alpha_modes = set()
    for block in re.split(r"\n[ \t]*\n", atlas.read_text(encoding="utf-8-sig").strip()):
        lines = block.splitlines()
        page_name = lines[0].strip()
        if not page_name.lower().endswith(".png"):
            continue
        page = (folder / page_name).resolve()
        if not page.is_relative_to(folder) or not page.is_file():
            raise ValueError(f"缺少图集贴图：{page_name}")
        pages[page_name] = page
        alpha_modes.add(any(re.fullmatch(r"\s*pma\s*:\s*true\s*", line, re.I) for line in lines[1:]))
    if not pages or len(alpha_modes) != 1:
        raise ValueError("图集缺少 PNG 页，或混用了不同的透明度设置。")

    metadata = read_object(folder / "资源说明.json")
    validation = metadata.get("validation", {})
    animations = tuple(item["name"] for item in validation.get("animations", [])
                       if isinstance(item, dict) and isinstance(item.get("name"), str))
    return SpineAsset(folder, skeleton, atlas, pages, version, alpha_modes.pop(), animations)


def preview_directories(root, name):
    """Locate development/portable-side output folders without hardcoding a date."""
    ancestors = (root, *root.parents)
    candidates = (base / name for parent in ancestors for base in (parent, parent / "outputs"))
    return tuple(dict.fromkeys(path for path in candidates if path.is_dir()))


def asset_libraries(root):
    return sorted((path for base in preview_directories(root, "game_assets")
                   for path in base.glob("*/06_Spine") if path.is_dir()), reverse=True)


def asset_pose(folder):
    """Use explicit names only; an animation called Idle can be a skill scene."""
    name = folder.name.casefold().removesuffix(".skel").split("__", 1)[0]
    parts = set(name.split("_"))
    if parts.intersection(("aim", "cover", "battle", "combat", "skillcut")):
        return BATTLE
    if parts.intersection(STANDING_TAGS):
        return STANDING
    return None


def default_asset(root, role, pose):
    role_id = ROLE_IDS.get(role)
    if not role_id:
        return None
    for library in asset_libraries(root):
        if pose == STANDING:
            # Only auto-bind the base costume and an explicit standing resource.
            # The opaque suffix on export folders is a checksum.
            labels = (f"{role_id}_{stem}" for tag in STANDING_TAGS
                      for stem in (f"00_{tag}", f"{tag}_00", tag))
            for label in labels:
                matches = sorted(path for path in library.glob(f"*/{label}__*") if path.is_dir())
                if len(matches) == 1:
                    return matches[0]
            continue
        for action in ("aim", "cover"):
            matches = sorted((library / "02_战斗动作").glob(f"{role_id}_{action}_00__*"))
            if len(matches) == 1:
                return matches[0]
    return None


def runtime_files(root, version, configured=""):
    directories = (Path(configured),) if configured else ()
    directories += tuple(parent / version for parent in preview_directories(root, "spine-runtime"))
    for folder in directories:
        script = folder / "spine-player.js"
        style = folder / "spine-player.css"
        if script.is_file() and style.is_file():
            return script, style
    return None
