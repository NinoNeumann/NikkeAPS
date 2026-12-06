"""End-to-end import from the unfiltered owned roster."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import re
import time
from pathlib import Path

import numpy as np
from PIL import Image

from ..data import WORKBOOK, read_object
from ..paths import application_root
from .nikke_extract import SLOTS, atomic_json, export_book
from .owned_pipeline import OwnedPipeline
from .owned_roster import EquipmentLayoutUnavailable, OwnedRoster, character_name, same_row, same_view
from .roster_portraits import RosterPortraits


def clean_template_name(name):
    return re.sub(r'[^\u3400-\u9fffA-Za-z0-9]', '', name).casefold()


def resolve_owned_name(roster, detail, match, used_names):
    if match is not None:
        name, name_evidence = match.name, None
    else:
        name, detail, name_evidence = roster.detail_name(detail)
    if name in used_names:
        raise ValueError(f'名称与已确认的角色重复：{name}')
    return name, detail, name_evidence


def export_owned(args, run, workbook, template_roles, pipeline):
    aliases = {}
    for role, positions in template_roles.items():
        for sheet, row, col in positions:
            raw = workbook[sheet].cell(row, col - 2).value.split('\n', 1)[1]
            key = clean_template_name(character_name(raw) or raw)
            aliases.setdefault(key, set()).add(role)
    existing, extra = {}, []
    for name, values in pipeline.records.items():
        maps = aliases.get(clean_template_name(name), set())
        if len(maps) == 1 and next(iter(maps)) not in existing:
            existing[next(iter(maps))] = values
        else:
            extra.append(pipeline.extra[name])
    export_book(args.workbook, run / WORKBOOK, existing, args.overwrite,
                supplemental=extra, allow_partial=True)


def collect_plan(roster, view):
    rows = []
    for (_, page), repeat in roster.pages(view):
        rows.extend(page[repeat:])
    return rows


def roster_signature(plan):
    return np.array([len(row) for row in plan]), np.stack([card.portrait for row in plan for card in row])


def positions_to_collect(args, run, plan):
    sizes, portraits = roster_signature(plan)
    if args.owned_retry:
        source = Path(args.owned_retry)
        report = read_object(source / '完成情况.json')
        pending = report.get('待补采顺位')
        if not pending or report.get('模式') != '按游戏列表全部导入':
            raise ValueError('指定批次没有可重试的全量采集顺位')
        with np.load(source / '名单快照.npz', allow_pickle=False) as previous:
            same_length = np.array_equal(sizes, previous['sizes'])
            if not same_length or portraits.shape != previous['portraits'].shape or np.any(
                    np.abs(portraits - previous['portraits']).mean(axis=(1, 2, 3)) > 12):
                raise RuntimeError('当前游戏名单、排序或卡图已变化，无法按原顺位安全补采')
        selected = {value for value in pending if type(value) is int and 0 < value <= len(portraits)}
    else:
        count = min(len(portraits), args.owned_limit) if args.owned_limit else len(portraits)
        selected = set(range(1, count + 1))
    if not selected:
        raise ValueError('没有可采集的有效角色顺位')
    np.savez_compressed(run / '名单快照.npz', sizes=sizes, portraits=portraits)
    return selected


def locate_row(roster, plan, target, view=None):
    view = view or roster.viewport()
    for _ in range(len(plan) * 4 + 3):
        _, shown = view
        for row in shown:
            if same_row(row, plan[target]):
                return view, row
        candidates = [i for i, row in enumerate(plan) if same_row(row, shown[0])]
        if len(candidates) != 1:
            raise RuntimeError('返回列表后无法将当前画面与已确认名单对应')
        delta = target - candidates[0]
        if delta == 0:
            raise RuntimeError('角色列表的位置与已确认名单不一致')
        direction = 1 if delta < 0 else -1
        following = roster.scroll(direction * (12 if abs(delta) > 4 else 2))
        if same_view(shown, following[1]):
            # Returning from details can leave the first wheel input unhandled.
            # Send a smaller step over a visible card before declaring a stall.
            visible = following[1][0]
            following = roster.scroll(direction, point=visible[len(visible) // 2].point)
            if same_view(shown, following[1]):
                raise RuntimeError(
                    f'无法滚动到计划中的角色位置（当前第 {candidates[0] + 1} 行，目标第 {target + 1} 行）'
                )
        view = following
    raise RuntimeError('无法重新定位到角色列表中的目标行')


def run_owned(desktop, workbook, template_roles, allowed, run, wall_start):
    args = desktop.args
    pipeline = OwnedPipeline(desktop, allowed, run, args.ocr_workers)
    roster = OwnedRoster(desktop)
    artwork = ThreadPoolExecutor(max_workers=1, thread_name_prefix='roster-art')
    library = artwork.submit(RosterPortraits, application_root())
    errors, ordered, selected = [], {}, set()
    unidentified = set()
    plan_complete = False
    total = 0
    stage = '确认游戏名单'
    try:
        print('正在确认全部已拥有角色，保留游戏当前排序…', flush=True)
        top = roster.prepare()
        plan = collect_plan(roster, top)
        total = sum(map(len, plan))
        plan_complete = True
        selected = positions_to_collect(args, run, plan)
        print(f'已确认从首行到底部，共 {total} 位角色。开始按列表顺序采集。', flush=True)
        view = roster.to_top(roster.viewport())
        in_detail = False
        previous_order = None
        previous_name = None
        portraits = library.result()
        known_names = {clean_template_name(name) for name in portraits.names()}
        locations = [(row_index, card) for row_index, row in enumerate(plan) for card in row]
        targets = sorted(selected)
        stage = '采集角色'
        upcoming = artwork.submit(portraits.match, locations[targets[0] - 1][1].art)
        for index, number in enumerate(targets):
            row_index, card = locations[number - 1]
            started = time.perf_counter()
            match_job = upcoming
            if index + 1 < len(targets):
                next_card = locations[targets[index + 1] - 1][1]
                upcoming = artwork.submit(portraits.match, next_card.art)
            detail, reading = None, None
            if in_detail and previous_order == number - 1:
                match = match_job.result()
                try:
                    detail, reading = advance_in_detail(roster, match, card, known_names, previous_name)
                except EquipmentLayoutUnavailable:
                    print('详情切换：无法确认装备栏，返回角色列表定位', flush=True)
            navigation = '详情快捷切换' if detail is not None else '列表进入'
            if detail is None:
                if in_detail:
                    desktop.return_list()
                view, current = locate_row(roster, plan, row_index, view)
                desktop.click(*current[card.column].point)
                view = None
                try:
                    detail = desktop.detail_frame()
                except EquipmentLayoutUnavailable as error:
                    in_detail = True
                    evidence = desktop.wait_line((16, 46, 115, 72), '详细', 2)
                    evidence.save(run / f'{number:03d}-布局待核对.png')
                    errors.append({'role': f'顺位 {number}', 'error': str(error)})
                    print(f'[{number}] {error}，保存截图后继续', flush=True)
                    continue
            in_detail = True
            match = match_job.result()
            try:
                name, detail, name_evidence = resolve_owned_name(roster, detail, match, ordered.values())
            except ValueError as error:
                detail.save(run / f'{number:03d}-身份待核对.png')
                reason = str(error)
                if match:
                    reason += f'；头像第一候选：{match.name}（匹配分数 {match.score:.3f}）'
                errors.append({'role': f'顺位 {number}', 'error': reason})
                print(f'[{number}] 角色身份待核对：{reason}', flush=True)
                name = f'顺位 {number:03d}（身份待核对）'
                ordered[number] = name
                unidentified.add(name)
                folder = run / f'{number:03d}-{name}'
                folder.mkdir()
                Image.fromarray(card.art).save(folder / '列表卡片.png')
                if match:
                    atomic_json(folder / '头像候选.json', asdict(match))
                pipeline.capture(number, name, folder, detail, started=started, navigation=navigation,
                                 identity='顺位已确认，名称待核对')
            else:
                ordered[number] = name
                folder = run / f'{number:03d}-{name}'
                folder.mkdir()
                identity = '完整名牌'
                if match is not None:
                    identity = '头像与名牌' if reading else '头像 Top 1'
                    evidence = asdict(match)
                    if reading:
                        evidence['文字核对'] = reading
                    atomic_json(folder / '头像身份.json', evidence)
                if name_evidence is not None:
                    name_evidence.save(folder / '完整名牌.png')
                pipeline.capture(number, name, folder, detail, started=started, navigation=navigation,
                                 identity=identity)
                previous_order, previous_name = number, name
    except (Exception, KeyboardInterrupt) as error:
        reason = f'{stage}：{type(error).__name__}: {error}'
        errors.append({'error': reason})
        print(f'停止：{reason}', flush=True)
        try:
            desktop.shot().save(run / '停止时.png')
        except (RuntimeError, KeyboardInterrupt):
            pass
    finally:
        artwork.shutdown(wait=True, cancel_futures=True)
        try:
            pipeline.close()
        except Exception as error:
            errors.append({'error': f'后台保存失败：{error}'})
        errors.extend(pipeline.issues)
        try:
            export_owned(args, run, workbook, template_roles, pipeline)
        except Exception as error:
            errors.append({'写表失败': str(error)})

    complete = [name for name, record in pipeline.records.items()
                if name not in unidentified and all(slot in record for slot in SLOTS)]
    issue_roles = {item.get('role') for item in pipeline.issues}
    pending = [i for i in sorted(selected) if ordered.get(i) not in complete or ordered.get(i) in issue_roles]
    missing = [ordered.get(i, f'顺位 {i}') for i in sorted(selected) if ordered.get(i) not in complete]
    report = {
        '模式': '按游戏列表全部导入',
        '账号名单已确认到底': plan_complete,
        '名单总数': total,
        '本轮目标数': len(selected),
        '已采集': complete,
        '已保存角色数': len(pipeline.records),
        '身份待核对角色数': len(unidentified),
        '未采集': missing,
        '待核对': errors,
        '待补采顺位': pending,
        'timing': pipeline.timing,
        '整批总耗时秒': time.perf_counter() - wall_start,
        '结果目录': str(run.resolve()),
        '模板': str(Path(args.workbook).resolve()),
    }
    atomic_json(run / '完成情况.json', report)
    print(f'已保存 {len(pipeline.records)} 位，装备已确认 {len(complete)}/{len(selected)} 位。结果：{run}', flush=True)
    return int(bool(errors or missing or not plan_complete)), report


def confirm_portrait_name(roster, detail, match, known_names, excluded=None):
    if match is None:
        return None
    mapped = clean_template_name(match.name)
    boxes = ((1636, 186, 1748, 225), (1647, 187, 1712, 222), (1684, 187, 1748, 222),
             (1650, 192, 1699, 222), (1650, 192, 1724, 222), (1665, 190, 1736, 220))
    for box in boxes:
        reading = roster.read_name(detail, box, 4)
        fragment = clean_template_name(reading or '')
        if not fragment or (excluded and fragment in clean_template_name(excluded)):
            continue
        if fragment != mapped and (len(fragment) < 2 or fragment not in mapped):
            continue
        if match.margin < 0 and fragment != mapped:
            continue
        # After an arrow click the previous and following roles can share a
        # base name. A clipped name has to distinguish the expected variant.
        if excluded is not None or (match.face_only and fragment != mapped):
            if {name for name in known_names if fragment in name} != {mapped}:
                continue
        return reading
    return None


def advance_in_detail(roster, match, card, known_names, previous_name):
    expected_caption = None
    if match is None and card.caption is not None:
        icon = Image.fromarray(card.caption)
        expected_caption = roster.read_name(icon, (0, 0, *icon.size), 5)
        if not expected_caption or len(clean_template_name(expected_caption)) < 2:
            return None, None
    if match is None and expected_caption is None:
        return None, None
    previous = roster.open_next()
    if previous is None:
        print('详情切换：箭头尚未稳定，返回角色列表定位', flush=True)
        return None, None
    original, point = previous
    started = time.perf_counter()
    until = started + 3.4
    changed, clicked_again = False, False
    while time.perf_counter() < until:
        image = roster.desktop.shot()
        changed = changed or roster.sidebar_changed(original, image)
        reading = confirm_portrait_name(roster, image, match, known_names, excluded=previous_name)
        if reading:
            image = roster.desktop.detail_frame()
            if confirm_portrait_name(roster, image, match, known_names, excluded=previous_name):
                return image, reading
        if expected_caption:
            name = roster.read_name(image, (1636, 186, 1748, 225), 4)
            if name == expected_caption and name != previous_name:
                image = roster.desktop.detail_frame()
                try:
                    full_name, image, _ = roster.detail_name(image)
                except ValueError:
                    return None, None
                if full_name == expected_caption:
                    return image, None
        if (not changed and not clicked_again and time.perf_counter() - started >= .9
                and roster.arrow_point(image) == point):
            roster.desktop.click(*point, .08)
            clicked_again = True
        time.sleep(.075)
    reason = '页面有变化，目标身份未通过核对' if changed else '点击后页面未切换'
    print(f'详情切换：{reason}，返回角色列表定位', flush=True)
    return None, None
