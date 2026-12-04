"""Read skill levels from the three badges on the verified skills panel."""

import re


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


def _confirmed_line(reader, first, second, box, confidence):
    try:
        before, a = reader.line(first, box, 4)
        after, b = reader.line(second, box, 4)
    except ValueError:
        return ""
    before, after = before.strip(), after.strip()
    return after if before == after and min(a, b) >= confidence else ""


def read_skill_levels(reader, first, second, confidence):
    result = {}
    for key, box in SKILL_BADGES.items():
        text = _confirmed_line(reader, first, second, box, confidence)
        if re.fullmatch(r"(?:[1-9]|10)", text):
            result[key] = int(text)
    return result


def read_collectible(reader, first, second, confidence):
    stage = _confirmed_line(reader, first, second, (789, 542, 838, 561), confidence)
    match = re.fullmatch(r"(\d{1,2})\s*阶段", stage)
    if not match:
        return {}
    record = {"level": int(match[1])}
    name = _confirmed_line(reader, first, second, (729, 563, 970, 592), confidence)
    if name:
        record["name"] = name
    rarity = _confirmed_line(reader, first, second, (1014, 352, 1044, 371), confidence)
    if rarity in {"R", "SR", "SSR"}:
        record["rarity"] = rarity
    return record
