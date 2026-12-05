"""Read skill levels from the three badges on the verified skills panel."""

import re

import cv2
import numpy as np
from PIL import Image, ImageOps


SKILL_TAB = (1496, 593, 1536, 614)
SKILL_PANEL = (1559, 523, 1600, 543)
EQUIPMENT_TAB = (1496, 548, 1536, 566)
COLLECTIBLE_ENTRY = (27, 185, 62, 199)
COLLECTIBLE_PANEL = (19, 45, 69, 70)
COLLECTIBLE_BACK = (49, 743, 89, 763)
SKILL_BADGES = {
    "skill1": (1597, 602, 1615, 616),
    "skill2": (1597, 658, 1615, 672),
    "burst": (1689, 637, 1721, 659),
}
SKILL_DIGITS = {
    "skill1": (1599, 603, 1613, 615),
    "skill2": (1599, 659, 1613, 671),
    "burst": (1696, 639, 1716, 657),
}


def _confirmed_line(reader, first, second, box, confidence):
    try:
        before, a = reader.line(first, box, 4)
        after, b = reader.line(second, box, 4)
    except ValueError:
        return ""
    before, after = before.strip(), after.strip()
    return after if before == after and min(a, b) >= confidence else ""


def shift_box(box, offset):
    left, top, right, bottom = box
    return left, top + offset, right, bottom + offset


def read_skill_levels(reader, first, second, confidence, *, offset=0):
    result = {}
    for key, box in SKILL_BADGES.items():
        tight = shift_box(SKILL_DIGITS[key], offset)
        text = _confirmed_line(reader, first, second, shift_box(box, offset), confidence)
        if not re.fullmatch(r"(?:[1-9]|10)", text):
            text = _confirmed_line(reader, first, second, tight, confidence)
        if not re.fullmatch(r"(?:[1-9]|10)", text):
            a, b = [skill_digit_image(frame, tight) for frame in (first, second)]
            text = _confirmed_line(reader, a, b, (0, 0, *a.size), confidence)
        if re.fullmatch(r"(?:[1-9]|10)", text):
            result[key] = int(text)
    return result


def skill_digit_image(frame, box):
    gray = np.asarray(frame.crop(box).convert('L'))
    digit = Image.fromarray(np.where(gray >= 175, 0, 255).astype(np.uint8))
    return ImageOps.expand(digit, border=3, fill=255).convert('RGB')


def read_collectible(reader, first, second, confidence):
    stage = _confirmed_line(reader, first, second, (789, 542, 838, 561), confidence)
    match = re.fullmatch(r"(\d{1,2})\s*阶段", stage)
    if not match:
        rarity = _confirmed_line(reader, first, second, (998, 390, 1080, 430), confidence)
        title = _confirmed_line(reader, first, second, COLLECTIBLE_PANEL, confidence)
        if rarity != 'SSR' or '珍藏品' not in title:
            return {}
        before, after = treasure_stars(first), treasure_stars(second)
        name = _confirmed_line(reader, first, second, (721, 526, 905, 554), confidence)
        result = {'rarity': 'SSR'}
        if before is not None and before == after:
            result['level'] = before
        if name:
            result['name'] = name
        return result
    record = {"level": int(match[1])}
    name = _confirmed_line(reader, first, second, (729, 563, 970, 592), confidence)
    if name:
        record["name"] = name
    rarity = _confirmed_line(reader, first, second, (1014, 352, 1044, 371), confidence)
    if rarity in {"R", "SR", "SSR"}:
        record["rarity"] = rarity
    return record


def treasure_stars(image):
    badge = np.asarray(image.crop((717, 501, 797, 529)).convert('RGB'))
    hue, saturation, value = np.moveaxis(cv2.cvtColor(badge, cv2.COLOR_RGB2HSV), 2, 0)
    y, x = np.where((hue >= 4) & (hue <= 35) & (saturation > 138) & (value > 170))
    if not len(x) or x.max() - x.min() < 55 or y.max() - y.min() < 14:
        return None
    interior = badge[y.min()+2:y.max()-1, x.min()+8:x.max()-7]
    mask = np.uint8(interior.min(axis=2) > 215)
    _, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    stars = [entry for entry in stats[1:] if 8 <= entry[2] <= 15 and 8 <= entry[3] <= 15
             and 55 <= entry[4] <= 115]
    return len(stars) if 1 <= len(stars) <= 3 else None


def empty_collectible_badge(image):
    pixels = np.asarray(image.crop((33, 162, 56, 183)).convert('L'))
    for y in (9, 10, 11):
        for x in (10, 11, 12):
            if (np.count_nonzero(pixels[y, x-6:x+7] > 225) >= 12
                    and np.count_nonzero(pixels[y-6:y+7, x] > 225) >= 12
                    and max(pixels[y-5, x-5], pixels[y-5, x+5],
                            pixels[y+5, x-5], pixels[y+5, x+5]) < 145):
                return True
    return False
