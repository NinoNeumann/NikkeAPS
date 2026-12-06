"""Read character badges from local game evidence and verify reference classes."""
from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image

from ..data import read_object
from ..paths import OCR_RESOURCES, PACKAGE_ROOT, preview_directories


PROFILE_FILE = "角色图鉴职业核验.json"
BADGE_CACHE = "角色图鉴属性.json"
RARITIES = ("SSR", "SR", "R")
ELEMENTS = ("燃烧", "水冷", "风压", "电击", "铁甲")
CLASSES = ("火力型", "防御型", "辅助型")
BURSTS = ("I", "II", "III", "ALL")
BADGE_REGIONS = {
    "rarity": ((1531, 158, 1620, 201), RARITIES),
    "element": ((1536, 435, 1583, 515), ELEMENTS),
    "burst": ((1566, 240, 1620, 318), BURSTS),
}


@dataclass(frozen=True)
class RoleTraits:
    rarity: str | None = None
    element: str | None = None
    profession: str | None = None
    burst: str | None = None

    @property
    def rarity_element(self):
        rarity = self.rarity or "稀有度未核实"
        element = self.element or "属性未核实"
        return f"{rarity} · {element}"

    @property
    def class_burst(self):
        profession = self.profession or "职业未核实"
        burst = "全阶段" if self.burst == "ALL" else self.burst
        return f"{profession} · 爆裂 {burst or '未核实'}"


@lru_cache(maxsize=1)
def badge_templates():
    result = {}
    for field, (_, values) in BADGE_REGIONS.items():
        candidates = {}
        for value in values:
            path = OCR_RESOURCES / f"gallery-{field}-{value}.png"
            try:
                with Image.open(path) as image:
                    candidates[value] = np.asarray(image.convert("RGB"))
            except OSError:
                continue
        if len(candidates) == len(values):
            result[field] = candidates
    return result


def read_badges(image):
    if image.size != (1793, 800):
        return {}
    badges = {}
    for field, candidates in badge_templates().items():
        region = np.asarray(image.crop(BADGE_REGIONS[field][0]).convert("RGB"))
        scores = sorted((float(cv2.matchTemplate(region, template, cv2.TM_CCOEFF_NORMED).max()), value)
                        for value, template in candidates.items())
        score, value = scores[-1]
        if score >= .94 and score - scores[-2][0] >= .17:
            badges[field] = value
    return badges


@lru_cache(maxsize=384)
def saved_badges(path, modified):
    try:
        with Image.open(path) as image:
            return read_badges(image)
    except OSError:
        return {}


def gallery_profiles(root):
    paths = [root / PROFILE_FILE]
    paths.extend(path for base in preview_directories(root, "game_assets")
                 for path in sorted(base.glob(f"*/{PROFILE_FILE}"), reverse=True))
    paths.append(PACKAGE_ROOT / "resources" / "game" / "verified-professions.json")
    profiles = {}
    for path in paths:
        try:
            for name, profile in read_object(path).items():
                if isinstance(profile, dict):
                    profiles.setdefault(name, profile)
        except (OSError, ValueError):
            continue
    return profiles


def role_traits(badges, profile, role_id=None):
    raw = {field: badges.get(field) if badges.get(field) in values else None
           for field, (_, values) in BADGE_REGIONS.items()}
    expected_id = profile.get("resource_id")
    if profile.get("requires_identity"):
        identity_matches = expected_id is not None and role_id == expected_id
    else:
        identity_matches = role_id is None or expected_id is None or role_id == expected_id
    if (identity_matches and profile.get("profession") in CLASSES
            and all(value is not None and profile.get(field) == value for field, value in raw.items())):
        raw["profession"] = profile["profession"]
    return RoleTraits(**raw)
