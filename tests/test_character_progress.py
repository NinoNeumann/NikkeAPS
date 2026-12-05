import unittest
from unittest.mock import Mock
from PIL import Image

from nikkeaps.extraction.character_progress import read_collectible, read_skill_levels


class CharacterProgressTests(unittest.TestCase):
    def test_only_matching_skill_reads_are_retained(self):
        reader = Mock()
        reader.line.side_effect = ([("10", .96), ("10", .98), ("07", .99), ("8", .99)]
                                   + [("", 0)] * 4 + [("6", .87), ("6", .98)] + [("", 0)] * 4)
        frame = Image.new("RGB", (1793, 800))
        self.assertEqual(read_skill_levels(reader, frame, frame, .90), {"skill1": 10})

    def test_collectible_stage_is_separate_from_rarity_and_name(self):
        reader = Mock()
        name = "午睡指挥官娃娃（限量版）"
        reader.line.side_effect = [("15阶段", .98)] * 2 + [(name, .98)] * 2 + [("SR", .98)] * 2
        self.assertEqual(read_collectible(reader, object(), object(), .90), {
            "level": 15, "name": name, "rarity": "SR",
        })
