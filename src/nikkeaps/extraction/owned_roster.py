"""Read the unfiltered owned-character grid in the game's current display order."""

from dataclasses import dataclass
import re
import time
import unicodedata

import cv2
import numpy as np

from ..paths import OCR_RESOURCES
from .nameplate import NameMarquee, mask_difference, nameplate_mask


TITLE = (16, 46, 82, 72)
SEARCH = (745, 239, 984, 268)
SEARCH_PLACEHOLDER = '搜索妮姬的名字'
QUICK_FILTERS = (761, 808, 854, 900, 940)
GRID_TOP, GRID_BOTTOM = 230, 681
ROW_HEIGHT = 178


class EquipmentLayoutUnavailable(RuntimeError):
    pass


@dataclass(frozen=True, eq=False)
class Card:
    column: int
    left: int
    bottom: int
    portrait: np.ndarray
    art: np.ndarray
    caption: np.ndarray | None = None

    @property
    def point(self):
        return self.left + 44, self.bottom - 79

    def matches(self, other):
        if self.column != other.column:
            return False
        # Unity can settle a card between two pixels after scroll snapping.
        return float(np.abs(self.portrait - other.portrait).mean()) <= 12


def same_row(first, second):
    return len(first) == len(second) and all(a.matches(b) for a, b in zip(first, second))


def same_view(first, second):
    return len(first) == len(second) and all(
        same_row(a, b) and abs(a[0].bottom - b[0].bottom) <= 2 for a, b in zip(first, second)
    )


def overlap(previous, current):
    for size in range(min(len(previous), len(current)), 0, -1):
        if all(same_row(a, b) for a, b in zip(previous[-size:], current[:size])):
            return size
    raise RuntimeError('相邻列表画面没有可确认的重叠角色，停止以免漏采')


def character_name(text):
    text = re.sub(r'\s+', '', unicodedata.normalize('NFKC', text))
    if not re.fullmatch(r'[\u3400-\u9fffA-Za-z0-9:·.、()!&-]{1,32}', text) or not re.search(
            r'[\u3400-\u9fffA-Za-z]', text) or '..' in text:
        return None
    if text in {'赛莲', '赛连'}:
        return '小美人鱼'
    return text.replace(':', '：').rstrip('.')


def button_active(pixels, x):
    red, green, blue = np.median(pixels[173:197, x - 12:x + 12], axis=(0, 1))
    if blue - red > 80 and green - red > 55:
        return True
    if max(red, green, blue) < 130 and blue - red < 30:
        return False
    raise ValueError('角色列表工具栏尚未就绪或样式未知')


class OwnedRoster:
    def __init__(self, desktop):
        self.desktop = desktop
        self.icons = [
            cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)[4:26, 3:22]
            for path in OCR_RESOURCES.glob('element-*.png')
        ]
        self.next_arrow = cv2.imdecode(
            np.fromfile(OCR_RESOURCES / 'detail-next-arrow.png', dtype=np.uint8), cv2.IMREAD_GRAYSCALE
        )
        self.order_button = None
        self.search_field = None

    def read_grid(self, image):
        pixels = np.asarray(image)
        grid_top = 278 if button_active(pixels, 715) else GRID_TOP
        bands = {}
        marks = {}
        for col in range(16):
            left = 66 + round(col * 104.8)
            hsv = cv2.cvtColor(pixels[grid_top:GRID_BOTTOM, left + 4:left + 85], cv2.COLOR_RGB2HSV)
            hue, saturation, value = np.moveaxis(hsv, 2, 0)
            strong = (saturation > 150) & (value > 145)
            coverage = np.stack([
                (strong & (hue >= low) & (hue <= high)).mean(axis=1)
                for low, high in ((17, 39), (81, 112), (129, 162))
            ]).max(axis=0)
            hits = np.flatnonzero(coverage >= .72) + grid_top
            stretches = np.split(hits, np.flatnonzero(np.diff(hits) > 1) + 1)
            for stretch in stretches:
                if len(stretch) < 5:
                    continue
                bottom = int(stretch[-1])
                if not grid_top + 155 <= bottom <= GRID_BOTTOM - 3:
                    continue
                marker = cv2.cvtColor(pixels[bottom - 155:bottom - 116, left - 4:left + 34],
                                      cv2.COLOR_RGB2BGR)
                marked = any(float(cv2.matchTemplate(marker, icon, cv2.TM_CCOEFF_NORMED).max()) >= .56
                             for icon in self.icons)
                face = pixels[bottom - 116:bottom - 56, left + 26:left + 78]
                portrait = cv2.resize(face, (24, 24), interpolation=cv2.INTER_AREA).astype(np.int16)
                # The footer can contain two saturated stripes per card.
                y = next((known for known in bands if abs(known - bottom) <= 12), bottom)
                art = cv2.cvtColor(pixels[bottom - 115:bottom - 55, left + 26:left + 75], cv2.COLOR_RGB2GRAY)
                columns = bands.setdefault(y, {})
                if col not in columns or columns[col].bottom < bottom:
                    caption = pixels[bottom - 19:bottom - 2, left + 43:left + 89].copy()
                    columns[col] = Card(col, left, bottom, portrait, art, caption)
                marks.setdefault(y, set())
                if marked:
                    marks[y].add(col)
        rows = []
        for y in sorted(bands):
            cols = bands[y]
            if len(marks[y]) < max(1, len(cols) // 2):
                continue
            if sorted(cols) != list(range(len(cols))):
                raise ValueError('角色卡片有缺口，等待完整画面')
            rows.append(tuple(cols[col] for col in range(len(cols))))
        if any(abs((b[0].bottom - a[0].bottom) - ROW_HEIGHT) > 4 for a, b in zip(rows, rows[1:])):
            raise ValueError('列表卡片的行间距不一致')
        if any(len(row) != 16 for row in rows[:-1]):
            raise ValueError('列表中间一行尚未加载完整')
        return rows

    def prepare(self):
        try:
            image = self.desktop.wait_line(TITLE, '妮姬', 1)
        except RuntimeError:
            self.desktop.from_hall()
            image = self.desktop.wait_line(TITLE, '妮姬')
        pixels = np.asarray(image)
        self.order_button = pixels[174:196, 997:1093].astype(np.int16).copy()
        for x in QUICK_FILTERS:
            if button_active(pixels, x):
                self.desktop.click(x, 185)
                time.sleep(.15)
                pixels = np.asarray(self.desktop.shot())
        if not button_active(pixels, 715):
            self.desktop.click(715, 185)
            time.sleep(.15)
        try:
            empty_search = self.desktop.wait_line(SEARCH, SEARCH_PLACEHOLDER, .6)
        except RuntimeError:
            self.desktop.click(990, 254)
            empty_search = self.desktop.wait_line(SEARCH, SEARCH_PLACEHOLDER, 2)
        self.search_field = np.asarray(empty_search)[243:263, 767:970].astype(np.int16).copy()
        return self.to_top(self.viewport())

    def viewport(self, timeout=10):
        until = time.perf_counter() + timeout
        last, run, reason = [], 0, '未检测到完整卡片'
        while time.perf_counter() < until:
            image = self.desktop.shot()
            pixels = np.asarray(image)
            try:
                clean = not any(button_active(pixels, x) for x in QUICK_FILTERS)
                same_order = float(np.abs(pixels[174:196, 997:1093] - self.order_button).mean()) < 9
                search_open = button_active(pixels, 715)
                empty = not search_open or float(np.abs(pixels[243:263, 767:970] - self.search_field).mean()) < 8
                reason = '筛选尚未关闭' if not clean else '排序控件变化' if not same_order else '搜索框内容变化' if not empty else '卡片仍在加载或移动'
                rows = self.read_grid(image) if clean and same_order and empty else []
            except ValueError as error:
                reason = str(error)
                rows = []
            if rows and same_view(last, rows):
                run += 1
                if run >= 2:
                    return image, rows
            else:
                run = 0
            last = rows
            time.sleep(.09)
        raise RuntimeError(f'无法确认角色列表已稳定：{reason}')

    def scroll(self, steps, *, point=(470, 660)):
        self.desktop.move(*point)
        self.desktop.pg.scroll(steps)
        time.sleep(.21)
        return self.viewport()

    def to_top(self, view):
        for _ in range(18):
            following = self.scroll(12)
            top_card = 456 if button_active(np.asarray(following[0]), 715) else 408
            if same_view(view[1], following[1]) and abs(following[1][0][0].bottom - top_card) <= 5:
                return following
            view = following
        raise RuntimeError('未能确认已到角色列表顶部')

    @staticmethod
    def open_space(image, rows):
        y = rows[-1][0].bottom + 27
        if y + 15 >= GRID_BOTTOM:
            return False
        area = np.asarray(image)[y:GRID_BOTTOM, 66:1730]
        return float((area.min(axis=2) < 121).mean()) < .015

    def pages(self, view):
        yield view, 0
        while True:
            following = self.scroll(-1)
            if same_view(view[1], following[1]):
                following = self.scroll(-1)
                if same_view(view[1], following[1]):
                    if self.open_space(*following):
                        return
                    raise RuntimeError('滚动没有移动，且无法确认已到角色列表底部')
            common = overlap(view[1], following[1])
            yield following, common
            view = following

    def detail_name(self, image):
        previous, still_since, name = None, None, None
        marquee = NameMarquee()
        until = time.perf_counter() + 13
        while time.perf_counter() < until:
            now = time.perf_counter()
            mask = nameplate_mask(image)
            glyphs = np.flatnonzero(mask.any(axis=0))
            at_rest = (len(glyphs) > 12 and glyphs[0] >= 1 and glyphs[-1] < mask.shape[1] - 1
                       and previous is not None and mask_difference(previous, mask) <= 18)
            if at_rest:
                if still_since is None:
                    still_since = now
                if now - still_since >= .34:
                    reading = self.read_name(image, (1636, 186, 1748, 225), 4)
                    if reading and reading == name:
                        return name, image, None
                    name = reading
            else:
                still_since, name = None, None
            previous = mask
            strip = marquee.push(mask)
            if strip is not None:
                box = (0, 0, *strip.size)
                reading = self.read_name(strip, box, 3)
                if reading and reading == self.read_name(strip, box, 5):
                    return reading, image, strip
            time.sleep(.085)
            image = self.desktop.shot()
        raise ValueError('角色详情名称未能以两帧完整确认')

    def read_name(self, image, box, scale):
        try:
            raw, score = self.desktop.fast.line(image, box, scale)
        except ValueError:
            return None
        return character_name(raw) if score >= .90 else None

    def open_next(self):
        """Click the detail arrow from an already confirmed equipment page."""
        self.desktop.detail_frame()
        self.desktop.move(1770, 446)
        previous = None
        deadline = time.perf_counter() + 1.4
        while time.perf_counter() < deadline:
            frame = self.desktop.shot()
            point = self.arrow_point(frame)
            if point is not None and point == previous:
                self.desktop.click(*point, .08)
                return frame, point
            previous = point
            time.sleep(.10)
        return None

    def arrow_point(self, image):
        area = np.asarray(image.convert('L'))[397:489, 1748:1785]
        scores = cv2.matchTemplate(area, self.next_arrow, cv2.TM_CCOEFF_NORMED)
        _, score, _, (x, y) = cv2.minMaxLoc(scores)
        if score < .91:
            return None
        height, width = self.next_arrow.shape
        return 1748 + x + width // 2, 397 + y + height // 2

    @staticmethod
    def sidebar_changed(before, after):
        box = (1618, 255, 1744, 309)
        first = np.asarray(before.crop(box).convert('L'), dtype=np.int16)
        second = np.asarray(after.crop(box).convert('L'), dtype=np.int16)
        return float(np.abs(first - second).mean()) > 7
