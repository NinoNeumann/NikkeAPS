"""Summarize the most recent capture that targeted the entire owned roster."""
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from .data import SLOTS, read_object


@dataclass(frozen=True)
class RosterOverview:
    batch: Path
    total: int
    saved: int
    pending_identities: int
    pending_equipment_levels: int
    collectibles: dict[str, int]

    @property
    def equipped(self):
        return sum(self.collectibles[key] for key in ("R", "SR", "SSR"))


def latest_roster_overview(batches):
    for batch in batches:
        try:
            report = read_object(batch / "完成情况.json")
            total = report.get("名单总数")
            if (report.get("模式") != "按游戏列表全部导入"
                    or report.get("账号名单已确认到底") is not True
                    or type(total) is not int or total <= 0
                    or report.get("本轮目标数") != total):
                continue
            records = read_object(batch / "records.json")
            if len(records) > total:
                continue
            collectibles = collectible_counts(batch, records, total)
        except (OSError, ValueError):
            continue
        identities = report.get("身份待核对角色数")
        if type(identities) is not int or not 0 <= identities <= len(records):
            identities = sum(name.startswith("顺位 ") and name.endswith("（身份待核对）") for name in records)
        return RosterOverview(batch, total, len(records), identities, pending_level_count(report), collectibles)
    return None


def collectible_counts(batch, records, total):
    counts = dict.fromkeys(("R", "SR", "SSR", "not_equipped"), 0)
    folders = defaultdict(list)
    for path in batch.iterdir():
        order, separator, name = path.name.partition("-")
        if separator and order.isascii() and order.isdigit() and name in records and path.is_dir():
            folders[name].append(path)
    for matches in folders.values():
        if len(matches) != 1:
            continue
        try:
            item = read_object(matches[0] / "角色养成.json").get("collectible")
        except (OSError, ValueError):
            continue
        if not isinstance(item, dict):
            continue
        if item.get("state") == "not_equipped":
            counts["not_equipped"] += 1
        elif item.get("rarity") in ("R", "SR", "SSR"):
            counts[item["rarity"]] += 1
    counts["unknown"] = total - sum(counts.values())
    return counts


def pending_level_count(report):
    # A single report row can contain several issues for the same character.
    slot_keys = {label: key for key, label in SLOTS.items()}
    slot_keys.update((key, key) for key in SLOTS)
    pending = set()
    issues = report.get("待核对")
    for item in issues if isinstance(issues, list) else ():
        if not isinstance(item, dict):
            continue
        role, error = item.get("role"), item.get("error")
        if not isinstance(role, str) or not isinstance(error, str):
            continue
        for issue in error.split("；"):
            slot, _, text = issue.strip().partition("：")
            if slot in slot_keys and text.startswith(("装备等级未识别", "装备等级采用 Top 1")):
                pending.add((role, slot_keys[slot]))
    return len(pending)
