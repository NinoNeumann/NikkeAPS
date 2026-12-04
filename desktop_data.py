"""Read settings and saved batches without loading the OCR runtime."""
import json
from pathlib import Path
import re


SLOTS = {"head": "头部", "body": "躯干", "arms": "手臂", "feet": "腿部"}
LABELS = {
    "优越": "优越代码伤害", "攻击": "攻击力", "装弹": "最大装弹数",
    "暴伤": "暴击伤害", "暴率": "暴击率", "蓄速": "蓄力速度",
    "蓄伤": "蓄力伤害", "命中": "命中率", "防御": "防御力",
}
WORKBOOK = "NIKKE练度统计-自动采集.xlsx"
BATCH_NAME = re.compile(r"\d{8}-\d{6}(?:-\d{6})?")


def read_object(path: Path):
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"{path.name} 的格式无效，应为 JSON 对象。")
    return value


def absolute_path(root: Path, value: str):
    return (root / Path(value).expanduser()).resolve()


def find_batches(roots):
    batches = set()
    for root in roots:
        if not root.is_dir():
            continue
        for path in root.iterdir():
            if (BATCH_NAME.fullmatch(path.name) and path.is_dir()
                    and any((path / name).is_file() for name in ("records.json", "完成情况.json"))):
                batches.add(path.resolve())
    return sorted(batches, key=lambda path: (path.name, str(path)), reverse=True)


def batch_summary(report, records):
    collected = len(report.get("已采集", records))
    if not report:
        return f"已采集 {collected} 位 · 暂无完成报告"
    return (f"已采集 {collected} 位 · 未采集 {len(report.get('未采集', []))} 位"
            f" · 待核对 {len(report.get('待核对', []))} 项")
