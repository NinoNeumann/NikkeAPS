"""Ordered persistence with independent game capture, OCR and disk workers."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from threading import local
import time

from ..data import EQUIPMENT_PANEL_BOX
from .character_progress import read_collectible, read_skill_levels
from .nikke_extract import SLOTS, SLOT_POINTS, atomic_json, equipment_icon_crop, make_reader
from .supplemental_sheet import supplemental_row


@dataclass
class PendingRole:
    number: int
    name: str
    folder: object
    detail: object
    started: float
    navigation: str
    identity: str
    capture_started: float = field(default_factory=time.perf_counter)
    equipment: dict = field(default_factory=dict)
    progress: dict = field(default_factory=dict)
    capture_errors: list = field(default_factory=list)
    capture_finished: float = 0


class OwnedPipeline:
    def __init__(self, desktop, allowed, run, workers):
        self.desktop = desktop
        self.args = desktop.args
        self.allowed = allowed
        self.run = run
        self.readers = local()
        self.ocr = ThreadPoolExecutor(max_workers=workers, thread_name_prefix='owned-ocr',
                                      initializer=self.init_reader)
        self.writer = ThreadPoolExecutor(max_workers=1, thread_name_prefix='owned-save')
        self.pending = deque()
        self.records = {}
        self.issues = []
        self.timing = []
        self.extra = {}
        self.ocr.submit(lambda: None)

    def init_reader(self):
        self.readers.value = make_reader(self.args.models, 2)

    def read_equipment(self, frames, index):
        return self.desktop.confirm_pair(frames, index, self.allowed, reader=self.readers.value)

    def read_progress(self, read, frames):
        return read(self.readers.value, *frames, self.args.confidence)

    def capture(self, number, name, folder, detail, *, started, navigation, identity):
        while self.pending and self.pending[0].done():
            self.pending.popleft().result()
        if len(self.pending) >= 3:
            self.pending.popleft().result()
        role = PendingRole(number, name, folder, detail, started, navigation, identity)
        try:
            self.desktop.active_folder = folder
            for i, slot in enumerate(SLOTS):
                self.desktop.click(*SLOT_POINTS[i])
                first, second, close = self.desktop.stable_modal(i)
                frames = first, second
                future = self.ocr.submit(self.read_equipment, frames, i)
                role.equipment[slot] = (frames, future)
                self.desktop.close_captured_modal(close)
            for key, capture, read in (
                ('skills', self.desktop.capture_skill_frames, read_skill_levels),
                ('collectible', self.desktop.capture_collectible_frames, read_collectible),
            ):
                frames = capture()
                if frames is not None:
                    future = None if len(frames) == 1 else self.ocr.submit(self.read_progress, read, frames)
                    role.progress[key] = (frames, future)
        except (Exception, KeyboardInterrupt) as error:
            role.capture_errors.append(f'{type(error).__name__}: {error}')
            raise
        finally:
            role.capture_finished = time.perf_counter()
            self.pending.append(self.writer.submit(self.save, role))
            print(f'[{number}] {name}：截图结束，等待后台识别', flush=True)

    def save(self, role):
        record, metadata, progress = {}, {}, {}
        issues = list(role.capture_errors)
        for i, slot in enumerate(SLOTS):
            frames, future = role.equipment.get(slot, (None, None))
            if future is None:
                issues.append(f'{slot}：未采集')
                continue
            frames[1].crop(EQUIPMENT_PANEL_BOX).save(role.folder / f'{slot}.png')
            try:
                values, info = future.result()
            except Exception as error:
                frames[0].crop(EQUIPMENT_PANEL_BOX).save(role.folder / f'{slot}-failed-0.png')
                issues.append(f'{slot}：{error}')
                continue
            record[slot] = values
            metadata[slot] = info
            atomic_json(role.folder / f'{slot}.json', info)
            if info.get('kind') != 'unequipped':
                equipment_icon_crop(role.detail, i).save(role.folder / f'{slot}-icon.png')
                if 'equipment_level' not in info:
                    issues.append(f'{slot}：装备等级未识别')

        for key, image, region in (
            ('skills', '技能', (1488, 517, 1751, 717)),
            ('collectible', '收藏品', (698, 104, 1101, 710)),
        ):
            frames, future = role.progress.get(key, (None, None))
            value = {}
            if frames is not None and len(frames) == 1:
                frames[0].crop((12, 143, 79, 218)).save(role.folder / '收藏品-未装备.png')
                value = {'state': 'not_equipped'}
            elif future is not None:
                frames[1].crop(region).save(role.folder / f'{image}.png')
                try:
                    value = future.result()
                except Exception as error:
                    issues.append(f'{image}：{error}')
            if len(value) < 3 and value.get('state') != 'not_equipped':
                issues.append(f'{image}：有字段尚未确认')
                if frames is not None:
                    frames[0].save(role.folder / f'{image}-待核对首帧.png')
                    frames[1].save(role.folder / f'{image}-待核对.png')
            progress[key] = value

        role.detail.save(role.folder / '角色.png')
        atomic_json(role.folder / '角色养成.json', progress)
        self.extra[role.name] = supplemental_row(role.number, role.name, record, metadata, progress)
        self.records[role.name] = record
        atomic_json(self.run / 'records.json', self.records)
        if issues:
            self.issues.append({'role': role.name, 'error': '；'.join(issues)})
        measure = {'role': role.name, 'order': role.number,
                   'navigation': role.navigation, 'identity': role.identity,
                   'navigation_identity_s': role.capture_started - role.started,
                   'capture_s': role.capture_finished - role.capture_started,
                   'capture_to_saved_s': time.perf_counter() - role.started,
                   'equipment_complete': len(record) == len(SLOTS)}
        self.timing.append(measure)
        atomic_json(role.folder / '耗时.json', measure)
        print(f'[{role.number}] {role.name}：已保存，待核对 {len(issues)} 项', flush=True)

    def close(self):
        try:
            self.ocr.shutdown(wait=True)
            self.writer.shutdown(wait=True)
            while self.pending:
                self.pending.popleft().result()
        finally:
            self.pending.clear()
