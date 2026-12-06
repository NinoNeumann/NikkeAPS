import tempfile
from dataclasses import replace
from threading import Event
import time
from types import SimpleNamespace
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
import cv2
from openpyxl import load_workbook
from PIL import Image

from nikkeaps.extraction.nikke_extract import DEFAULT_BOOK, SLOTS, SLOT_POINTS, export_book
from nikkeaps.extraction.oneclick import equipment_heading_offset
from nikkeaps.extraction.owned_batch import advance_in_detail, confirm_portrait_name, locate_row, resolve_owned_name
from nikkeaps.extraction.owned_pipeline import OwnedPipeline
from nikkeaps.extraction.owned_roster import Card, character_name, overlap, same_view
from nikkeaps.extraction.roster_portraits import PortraitMatch, RosterPortraits
from nikkeaps.extraction.supplemental_sheet import HEADERS, supplemental_row
from nikkeaps.media.character_icons import character_collectible_icon
from nikkeaps.paths import OCR_RESOURCES


class OwnedImportTests(unittest.TestCase):
    def test_display_name_preserves_variant_and_product_number(self):
        self.assertEqual(character_name("产品08"), "产品08")
        self.assertEqual(character_name("红莲: 暗影"), "红莲：暗影")
        self.assertIsNone(character_name("红莲…"))

    def test_overlapping_cards_keep_order_and_reject_a_gap(self):
        def row(value, bottom):
            portrait = np.full((24, 24, 3), value, dtype=np.int16)
            art = np.zeros((60, 49), dtype=np.uint8)
            return (Card(0, 66, bottom, portrait, art),)

        first = [row(70, 408), row(120, 586)]
        second = [row(123, 546)]
        self.assertEqual(overlap(first, second), 1)
        self.assertFalse(same_view(first, second))
        with self.assertRaises(RuntimeError):
            overlap(first, [row(200, 490)])

    def test_locating_a_row_retries_an_unchanged_view_over_a_visible_card(self):
        art = np.zeros((60, 49), dtype=np.uint8)
        plan = [
            (Card(0, 66, 516, np.full((24, 24, 3), value, dtype=np.int16), art),)
            for value in (20, 60, 100, 140)
        ]
        current = (None, [plan[0]])
        target = (None, [plan[3]])
        roster = Mock()
        roster.scroll.side_effect = [current, target]

        self.assertEqual(locate_row(roster, plan, 3, current), (target, plan[3]))
        self.assertEqual(roster.scroll.call_args_list[0].args, (-2,))
        roster.scroll.assert_called_with(-1, point=plan[0][0].point)

        roster.scroll.side_effect = [current, current]
        with self.assertRaisesRegex(RuntimeError, '当前第 1 行，目标第 4 行'):
            locate_row(roster, plan, 3, current)

    def test_template_outside_character_can_export_on_its_own(self):
        row = supplemental_row(155, "产品08", {"head": {}}, {"head": {"kind": "unequipped"}},
                               {"collectible": {"state": "not_equipped"}})
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "result.xlsx"
            export_book(DEFAULT_BOOK, destination, {}, supplemental=[row], allow_partial=True)
            source, copy = load_workbook(DEFAULT_BOOK), load_workbook(destination)
            self.assertEqual(copy.sheetnames[:-1], source.sheetnames)
            values = list(copy["模板外角色"].values)
            fields = dict(zip(values[0], values[1]))
            self.assertEqual(values[0], HEADERS)
            self.assertEqual(fields["角色"], "产品08")
            self.assertEqual(fields["收藏品状态"], "未装备")
            self.assertEqual(fields["头部 状态"], "未穿戴")
            self.assertIsNone(fields["躯干 攻击 (%)"])

    def test_normal_and_limited_commander_dolls_resolve_to_their_weapon_icons(self):
        filenames = {
            "午睡": "mi_favoriteitem_sr_00.png",
            "咖啡": "mi_favoriteitem_smg_00.png",
            "战斗": "si_favoriteitem_sg_00.png",
            "料理": "si_favoriteitem_ar_00.png",
            "购物": "si_favoriteitem_mg_00.png",
            "运动": "si_favoriteitem_rl_00.png",
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            library = root / "game_assets/20261205/01_收藏品与角色技能图标/01_收藏品玩偶"
            library.mkdir(parents=True)
            for filename in filenames.values():
                (library / filename).touch()
            for title, filename in filenames.items():
                for rarity, suffix in (("R", ""), ("SR", "（限量版）")):
                    name = f"{title}指挥官娃娃{suffix}"
                    with self.subTest(name=name, rarity=rarity):
                        self.assertEqual(character_collectible_icon(root, name, rarity=rarity),
                                         library / filename)
            self.assertIsNone(character_collectible_icon(root, "未知指挥官娃娃（限量版）", rarity="SR"))

    def test_treasure_icon_is_selected_by_role_instead_of_item_text(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = root / "game_assets/20261205/01_收藏品与角色技能图标/02_角色珍藏品/小图标"
            icon = base / "c101_德雷克" / "si_favoriteitem_c101_00.png"
            icon.parent.mkdir(parents=True)
            icon.touch()
            self.assertEqual(character_collectible_icon(root, "", role="德雷克", rarity="SSR"), icon)
            self.assertIsNone(character_collectible_icon(root, "反派模型", role="爱丽丝", rarity="SSR"))

    def test_two_skin_hits_count_as_one_role(self):
        rng = np.random.default_rng(42)
        art = rng.integers(0, 255, (70, 64), dtype=np.uint8)
        other = rng.integers(0, 255, (70, 64), dtype=np.uint8)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            portraits = RosterPortraits(root)
            portraits.references = [
                ("c225", "红莲：暗影", "skin00.png", art),
                ("c225", "红莲：暗影", "skin01.png", art.copy()),
                ("c222", "红莲", "skin00.png", other),
            ]
            from nikkeaps.extraction.roster_portraits import PACKED_LIBRARY
            portraits.write_library(root / PACKED_LIBRARY)
            result = RosterPortraits(root).match(art[4:64, 4:53])
            self.assertEqual(result.character_id, "c225")
            self.assertGreater(result.margin, .15)
            mixed = art[4:64, 4:53].copy()
            mixed[34:] = other[38:64, 4:53]
            face = RosterPortraits(root).match(mixed)
            self.assertEqual(face.character_id, "c225")
            self.assertTrue(face.face_only)

    def test_detail_arrow_checks_that_the_title_changed_to_the_next_role(self):
        roster = Mock()
        old, updated = object(), object()
        match = PortraitMatch("c225", "红莲：暗影", "skin01.png", .95, .31)
        roster.open_next.return_value = (old, (1767, 444))
        roster.sidebar_changed.side_effect = lambda previous, current: current is updated
        roster.desktop.shot.side_effect = [old, updated]
        roster.desktop.detail_frame.return_value = updated
        roster.read_name.side_effect = lambda image, *args: "红莲" if image is old else "暗影"
        self.assertIsNone(confirm_portrait_name(roster, old, match, {"红莲暗影"}, excluded="红莲"))
        self.assertEqual(advance_in_detail(roster, match, None, {"红莲暗影"}, "红莲"), (updated, "暗影"))
        roster.open_next.assert_called_once()

    def test_below_threshold_first_candidate_can_be_confirmed_with_distinctive_text(self):
        library = RosterPortraits(Path(tempfile.gettempdir()) / "nikke-no-portrait-library")
        image = np.zeros((60, 49), dtype=np.uint8)
        library.references = [
            ("c355", "安克：天真的女仆", "maid.png", image),
            ("c355", "安克：天真的女仆", "maid-skin.png", image),
            ("c351", "安克", "anchor.png", image),
        ]
        scores = iter((.62, .60, .55, .85, .83, .48))
        with patch("nikkeaps.extraction.roster_portraits.cv2.matchTemplate",
                   side_effect=lambda *args: np.array([[next(scores)]], dtype=np.float32)):
            candidate = library.match(image)
        self.assertEqual(candidate.character_id, "c355")
        self.assertFalse(candidate.passes_threshold)
        self.assertGreater(candidate.margin, .14)

        roster = Mock()
        detail = object()
        self.assertEqual(resolve_owned_name(roster, detail, candidate, ()), (candidate.name, detail, None))
        roster.detail_name.assert_not_called()
        names = {"安克", "安克天真的女仆"}
        roster.read_name.return_value = "安克"
        self.assertIsNone(confirm_portrait_name(roster, object(), candidate, names))
        roster.read_name.return_value = "安克：天"
        self.assertEqual(confirm_portrait_name(roster, object(), candidate, names), "安克：天")
        unnamed_ahead = replace(candidate, margin=-.03)
        self.assertIsNone(confirm_portrait_name(roster, object(), unnamed_ahead, names))
        roster.read_name.return_value = "安克：天真的女仆"
        self.assertEqual(confirm_portrait_name(roster, object(), unnamed_ahead, names), "安克：天真的女仆")

    def test_owned_identity_reads_nameplate_if_no_portrait_and_protects_existing_roles(self):
        roster = Mock()
        detail, nameplate = object(), object()
        roster.detail_name.return_value = ("鲁德米拉", detail, nameplate)
        self.assertEqual(resolve_owned_name(roster, object(), None, ()), ("鲁德米拉", detail, nameplate))
        match = PortraitMatch("c190", "鲁德米拉", "portrait.png", .83, .15, passes_threshold=False)
        with self.assertRaisesRegex(ValueError, "名称与已确认的角色重复"):
            resolve_owned_name(roster, detail, match, ("鲁德米拉",))

    def test_game_can_capture_the_next_role_while_ocr_is_busy(self):
        desktop = Mock()
        desktop.args = SimpleNamespace(models="models", confidence=.90)
        desktop.sidebar_offset = 0
        frame = Image.new("RGB", (1793, 800))
        desktop.shot.return_value = frame
        desktop.stable_modal.return_value = (frame, frame, (0, 0))
        desktop.capture_skill_frames.return_value = None
        desktop.capture_collectible_frames.return_value = (frame,)
        started, release = Event(), Event()

        def recognize(*args, **kwargs):
            started.set()
            if not release.wait(5):
                raise RuntimeError("Test OCR did not receive its release signal")
            return {}, {"kind": "unequipped"}

        desktop.confirm_pair.side_effect = recognize
        with tempfile.TemporaryDirectory() as directory, patch(
            "nikkeaps.extraction.owned_pipeline.make_reader", return_value=object()
        ):
            root = Path(directory)
            pipeline = OwnedPipeline(desktop, {}, root, 1)
            try:
                for index, role in enumerate(("首位", "次位"), 1):
                    folder = root / role
                    folder.mkdir()
                    pipeline.capture(index, role, folder, frame, started=time.perf_counter(),
                                     navigation="测试", identity="测试")
                self.assertTrue(started.wait(2))
                self.assertEqual(desktop.stable_modal.call_count, 8)
                self.assertFalse((root / "records.json").exists())
            finally:
                release.set()
                pipeline.close()
            self.assertEqual(list(pipeline.records), ["首位", "次位"])

    def test_confirmed_empty_tiles_do_not_open_equipment_popups(self):
        frame = Image.new("RGB", (1793, 800))
        for slot, (x, y) in zip(SLOTS, SLOT_POINTS):
            tile = Image.open(OCR_RESOURCES / f"empty-tile-{slot}.png")
            frame.paste(tile.convert("RGB"), (x - 18, y - 15))
        desktop = Mock()
        desktop.args = SimpleNamespace(models="models", confidence=.90)
        desktop.sidebar_offset = 0
        desktop.shot.return_value = frame
        desktop.capture_skill_frames.return_value = None
        desktop.capture_collectible_frames.return_value = (frame,)
        with tempfile.TemporaryDirectory() as directory, patch(
            "nikkeaps.extraction.owned_pipeline.make_reader", return_value=object()
        ):
            root = Path(directory)
            role = root / "未装备"
            role.mkdir()
            pipeline = OwnedPipeline(desktop, {}, root, 1)
            try:
                pipeline.capture(1, "未装备", role, frame, started=time.perf_counter(),
                                 navigation="测试", identity="测试")
            finally:
                pipeline.close()
            desktop.click.assert_not_called()
            self.assertEqual(pipeline.records["未装备"], {slot: {} for slot in SLOTS})

    def test_equipment_heading_tracks_the_vertical_sidebar_offset(self):
        source = OCR_RESOURCES / "detail-equipment-heading.png"
        heading = cv2.imdecode(np.fromfile(source, np.uint8), cv2.IMREAD_GRAYSCALE)
        bitmap = Image.open(source)
        for dy in (0, -26):
            with self.subTest(offset=dy):
                frame = Image.new("L", (1793, 800))
                frame.paste(bitmap, (1551, 525 + dy))
                self.assertEqual(equipment_heading_offset(frame, heading), dy)
