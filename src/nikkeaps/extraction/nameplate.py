"""Read the visible nameplate, including names displayed as a marquee."""

import numpy as np
from PIL import Image, ImageOps


def nameplate_mask(image):
    gray = np.asarray(image.convert('L'))
    x = np.arange(1647, 1741)
    y = np.rint(208 - .085 * (x - 1647)).astype(int)
    return gray[y + np.arange(-12, 13)[:, None], x][:, 7:82] > 154


def mask_difference(first, second):
    return np.count_nonzero(first != second)


class NameMarquee:
    def __init__(self):
        self.ready = False
        self.frames = []

    def push(self, mask):
        if mask.sum() < 12:
            result = self.assemble() if self.ready and len(self.frames) > 1 else None
            self.frames.clear()
            self.ready = True
            return result
        if not self.ready:
            return None
        if not self.frames:
            # After a blank, the leading glyph enters at the right.
            if np.flatnonzero(mask.any(axis=0))[-1] < mask.shape[1] * .65:
                self.ready = False
                return None
            self.frames.append((mask, 0))
            return None
        previous, offset = self.frames[-1]
        shift = self.find_shift(previous, mask)
        if shift is None:
            if len(self.frames) == 1 and np.flatnonzero(mask.any(axis=0))[0] > mask.shape[1] * .8:
                self.frames[0] = (mask, 0)
                return None
            self.ready = False
            self.frames.clear()
            return None
        self.frames.append((mask, offset + shift))
        return None

    @staticmethod
    def find_shift(previous, current):
        width = previous.shape[1]
        best_score, best_shift = 0., None
        for shift in range(27):
            a, b = previous[:, shift + 3:width - 3], current[:, 3:width - shift - 3]
            union = np.count_nonzero(a | b)
            if union < 15:
                continue
            score = np.count_nonzero(a & b) / union
            if score > best_score:
                best_score, best_shift = score, shift
        return best_shift if best_score >= .55 else None

    def assemble(self):
        first, _ = self.frames[0]
        last, final_offset = self.frames[-1]
        if final_offset < 20 or np.flatnonzero(last.any(axis=0))[0] > 14:
            return None
        width = first.shape[1]
        result = np.zeros((first.shape[0], width + final_offset), dtype=bool)
        weights = np.full(result.shape[1], -1)
        priority = np.minimum(np.arange(width), np.arange(width)[::-1])
        for frame, offset in self.frames:
            sl = slice(offset, offset + width)
            take = priority > weights[sl]
            result[:, sl][:, take] = frame[:, take]
            weights[sl][take] = priority[take]
        cols = np.flatnonzero(result.any(axis=0))
        if len(cols) < 16:
            return None
        glyphs = result[:, cols[0]:cols[-1] + 1]
        return ImageOps.expand(Image.fromarray(np.where(glyphs, 0, 255).astype(np.uint8)), border=5,
                               fill=255).convert('RGB')
