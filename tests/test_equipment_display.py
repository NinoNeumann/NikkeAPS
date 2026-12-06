from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image

from nikkeaps.data import EquipmentEvidence
from nikkeaps.extraction.nikke_extract import canonical_role, search_queries, template
from nikkeaps.extraction.ocr_fast import FastEquipmentOCR
from nikkeaps.media.equipment_icons import EquipmentIcon, match_equipment_icon
from nikkeaps.paths import WORKBOOK_TEMPLATE, application_root


class EquipmentDisplayTests(unittest.TestCase):
    def test_levels_keep_zero_and_require_two_agreeing_reads(self):
        reader = FastEquipmentOCR(None, None)
        image = Image.new("RGB", (1793, 800))
        for readings, expected in (
            ([("00", .99), ("00", .98)], 0),
            ([("04", .99), ("05", .99)], None),
            ([("01", .99), ValueError("单行文字未识别")], None),
            ([("O1", .89), ("1", .88)], None),
        ):
            with self.subTest(readings=readings), patch.object(reader, "line", side_effect=readings):
                evidence = {"close": [1048, 92]}
                reader.confirm_equipment_level(image, image, evidence, evidence)
                self.assertEqual(EquipmentEvidence(None, None, evidence).level, expected)
                self.assertNotIn("equipment_level_review", evidence)

    def test_weak_level_reads_keep_highest_scoring_valid_candidate_with_review(self):
        reader = FastEquipmentOCR(None, None)
        image = Image.new("RGB", (1793, 800))
        for readings, expected, score in (
            ([("01", .86), ("07", .84)], 1, .86),
            ([("04", .89), ("05", .99)], 5, .99),
            ([("01", .85), ValueError("单行文字未识别")], 1, .85),
            ([("00", .88), ("01", .88)], 1, .88),
        ):
            with self.subTest(readings=readings), patch.object(reader, "line", side_effect=readings):
                evidence = {"close": [1048, 92]}
                reader.confirm_equipment_level(image, image, evidence, evidence)
                self.assertEqual(evidence["equipment_level"], expected)
                self.assertEqual(evidence["equipment_level_score"], score)
                self.assertIn(f"{expected:02d}（置信度 {score:.1%}）", evidence["equipment_level_review"])
                self.assertEqual(len(evidence["equipment_level_candidates"]), 2)

    def test_matching_returns_catalog_art_and_rejects_ambiguous_matches(self):
        def artwork(seed, name):
            pixels = np.full((128, 128, 4), 255, dtype=np.uint8)
            pattern = np.random.default_rng(seed).integers(0, 255, (16, 16), dtype=np.uint8)
            gray = cv2.resize(pattern, (128, 128), interpolation=cv2.INTER_NEAREST)
            pixels[:, :, :3] = gray[:, :, None]
            ok, png = cv2.imencode(".png", pixels)
            self.assertTrue(ok)
            return EquipmentIcon(name, name, png.tobytes()), gray

        correct, pixels = artwork(1, "correct")
        other, _ = artwork(2, "other")
        duplicate = EquipmentIcon("same art", "same art", correct.png)
        panel = np.full((695, 388), 245, dtype=np.uint8)
        panel[77:147, 158:228] = cv2.resize(pixels, (70, 70), interpolation=cv2.INTER_AREA)
        panel[77:147, 158:177] = 95
        with TemporaryDirectory() as folder:
            path = Path(folder) / "head.png"
            ok, png = cv2.imencode(".png", panel)
            self.assertTrue(ok)
            path.write_bytes(png.tobytes())
            evidence = EquipmentEvidence(None, path, {"close": [1048, 92]})
            self.assertEqual(match_equipment_icon((other, correct), evidence), correct)
            self.assertIsNone(match_equipment_icon((correct, duplicate), evidence))

    def test_little_mermaid_is_the_game_and_workbook_name(self):
        workbook, roles, _ = template(application_root() / WORKBOOK_TEMPLATE)
        self.assertIn("小美人鱼", roles)
        self.assertEqual(search_queries(workbook, roles)["小美人鱼"], "小美人鱼")
        self.assertEqual(canonical_role("赛莲"), "小美人鱼")
        self.assertEqual(canonical_role("赛连"), "小美人鱼")
