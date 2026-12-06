"""Match roster card artwork against locally extracted game card images."""

from dataclasses import dataclass
import json
import re

import cv2
import numpy as np
from PIL import Image

from ..paths import preview_directories
from ..media.game_source import current_asset_library
from .owned_roster import character_name


@dataclass(frozen=True)
class PortraitMatch:
    character_id: str
    name: str
    asset: str
    score: float
    margin: float
    face_only: bool = False
    passes_threshold: bool = True


CARD_ASSETS = '*/02_其他素材完整分类/01_角色静态图片/icons-char-mi(hd)/*/可用单图/mi_*.png'
NAME_INDEX = '*/10_角色与Spine名称对应/角色编号对应.json'
ASSET_ID = re.compile(r'mi_(c\d+)_(\d+)(?:_.*)?$')
PACKED_LIBRARY = 'roster-portraits.npz'


class RosterPortraits:
    def __init__(self, root):
        directories = preview_directories(root, 'game_assets')
        self.references = []
        file = root / PACKED_LIBRARY
        if current_asset_library(root) is None and file.is_file():
            try:
                self.references = self.read_library(file)
            except (OSError, ValueError, KeyError):
                pass
            if self.references:
                return
        names = {}
        for directory in directories:
            for index in sorted(directory.glob(NAME_INDEX), reverse=True):
                try:
                    items = json.loads(index.read_text(encoding='utf-8-sig'))
                except (OSError, ValueError):
                    continue
                if not isinstance(items, list):
                    continue
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    role_id, raw_name = item.get('characterId'), item.get('gameName')
                    if isinstance(role_id, str) and isinstance(raw_name, str):
                        name = character_name(raw_name)
                        if name:
                            names.setdefault(role_id, set()).add(name)
        if not names:
            return
        seen = set()
        for directory in directories:
            for path in sorted(directory.glob(CARD_ASSETS), reverse=True):
                match = ASSET_ID.fullmatch(path.stem.split('__', 1)[0])
                if match is None or path.name in seen:
                    continue
                role_id = match[1]
                role_names = names.get(role_id, set())
                try:
                    with Image.open(path) as source:
                        image = source.convert('RGBA')
                    background = Image.new('RGBA', image.size, 'white')
                    background.alpha_composite(image)
                    gray = np.asarray(background.convert('L'))
                except (OSError, ValueError):
                    continue
                seen.add(path.name)
                name = next(iter(role_names)) if len(role_names) == 1 else None
                for width in (82, 86, 90):
                    height = round(gray.shape[0] * width / gray.shape[1])
                    if height >= 60:
                        art = cv2.resize(gray, (width, height), interpolation=cv2.INTER_AREA)
                        self.references.append((role_id, name, path.name, art))

    @staticmethod
    def read_library(file):
        result = []
        with np.load(file, allow_pickle=False) as library:
            data = library['pixels']
            offset = 0
            for (role_id, name, asset), (height, width) in zip(library['names'], library['shapes'], strict=True):
                size = int(height) * int(width)
                if width < 60 or height < 60 or size > data.size - offset:
                    raise ValueError('头像匹配素材索引格式无效')
                result.append((str(role_id), str(name) or None, str(asset),
                               data[offset:offset + size].reshape((height, width))))
                offset += size
            if offset != data.size:
                raise ValueError('头像匹配素材索引长度不符')
        return result

    def write_library(self, file):
        if not self.references:
            return
        np.savez_compressed(
            file,
            names=np.array([(role_id, name or '', asset) for role_id, name, asset, _ in self.references]),
            shapes=np.array([art.shape for _, _, _, art in self.references], dtype=np.uint16),
            pixels=np.concatenate([art.ravel() for _, _, _, art in self.references]),
        )

    def match(self, query):
        best = {}
        for role_id, name, asset, art in self.references:
            scores = cv2.matchTemplate(art, query, cv2.TM_CCOEFF_NORMED)
            _, score, _, (left, top) = cv2.minMaxLoc(scores)
            if role_id not in best or score > best[role_id][0]:
                matched = art[top:top + query.shape[0], left:left + query.shape[1]]
                best[role_id] = (score, name, asset, matched)
        if len(best) < 2:
            return self.match_face(query[:34])
        (role_id, (score, name, asset, matched)), (_, (runner_up, *_)) = sorted(
            best.items(), key=lambda item: item[1][0], reverse=True
        )[:2]
        margin = score - runner_up
        if not name or score < .90 or margin < .15:
            return self.match_face(query[:34])
        # Independently confirm the match in the upper and lower portions of
        # the same art at the winning scale and alignment.
        upper, lower = [
            float(cv2.matchTemplate(matched[start:end], query[start:end], cv2.TM_CCOEFF_NORMED)[0, 0])
            for start, end in ((0, 30), (30, 60))
        ]
        if min(upper, lower) >= .78:
            return PortraitMatch(role_id, name, asset, score, margin)
        return self.match_face(query[:34])

    def match_face(self, face):
        # Keep face alignment independent of collars, weapons and lower-card overlays.
        best = {}
        for role_id, name, asset, art in self.references:
            score = float(cv2.matchTemplate(art, face, cv2.TM_CCOEFF_NORMED).max())
            if role_id not in best or score > best[role_id][0]:
                best[role_id] = (score, name, asset)
        ranked = sorted(best.items(), key=lambda item: (-item[1][0], item[0]))
        named = next((item for item in ranked if item[1][1]), None)
        if named is None:
            return None
        role_id, (score, name, asset) = named
        runner_up = next((item[1][0] for item in ranked if item[0] != role_id), score)
        margin = score - runner_up
        return PortraitMatch(role_id, name, asset, score, margin, face_only=True,
                             passes_threshold=score >= .88 and margin >= .14)

    def names(self):
        return {name for _, name, _, _ in self.references if name}
