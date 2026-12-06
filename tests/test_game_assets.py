from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from PIL import Image

from nikkeaps.media.equipment_icons import equipment_icons
from nikkeaps.media.gallery_portraits import GalleryArtwork
from nikkeaps.media.game_import import PORTRAIT_INDEX, StaticAssets, readable_bundles, reuse_assets
from nikkeaps.media.game_source import Bundle, cache_bundles, catalog_keys, resource_cache, write_json
from nikkeaps.media.spine_standing import standing_costumes


class Sprite:
    type = SimpleNamespace(name="Sprite")

    def __init__(self, name):
        self.name = name

    def peek_name(self):
        return self.name

    def read(self):
        return SimpleNamespace(image=Image.new("RGBA", (128, 128), (120, 30, 40, 255)))


class GameAssetsTests(unittest.TestCase):
    def test_refresh_reuses_only_matching_asset_groups(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            library = root / "library"
            portrait_index = library / "current" / PORTRAIT_INDEX / "角色静态图片索引.json"
            write_json(portrait_index, {"导入": []})
            write_json(library / "current" / "07_装备图标" / "test.json", {})
            report = {"静态资源版本": {PORTRAIT_INDEX: "same", "07_装备图标": "old"},
                      "素材": {"角色头像": 18, "装备图标": 72}, "异常": {}}
            destination = root / "refreshed"
            copied = reuse_assets(library, report, {PORTRAIT_INDEX: "same", "07_装备图标": "new"}, destination)
            self.assertEqual(copied, {PORTRAIT_INDEX: {"角色头像": 18}})
            self.assertTrue((destination / PORTRAIT_INDEX / portrait_index.name).is_file())
            self.assertFalse((destination / "07_装备图标").exists())

    def test_catalog_matches_nested_plain_and_flat_protected_cache(self):
        with TemporaryDirectory() as temp:
            game = Path(temp)
            cache = game / "cache"
            catalogs = game / "catalogs"
            catalogs.mkdir()
            plain, protected = "1" * 32, "2" * 32
            first = cache / plain / ("a" * 32) / "__data"
            second = cache / "flat-cache" / protected
            for path, header in ((first, b"UnityFS"), (second, b"NKAB\0\0\0")):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(header)
            write_json(catalogs / "main.json", {"m_InternalIds": [
                f"{{host}}/icons-equip(hd)_assets_all_{plain}.bundle",
                f"{{host}}/spinestandingcharactergroup(hd)_assets_spine/standing/c010/00_hd_{protected}.bundle",
            ]})
            entries = catalog_keys(game, catalogs)
            bundles = {bundle.digest: bundle for bundle in cache_bundles(cache, entries)}
            self.assertEqual(set(bundles), {plain, protected})
            self.assertFalse(bundles[plain].protected)
            self.assertEqual(bundles[protected].character_id, "c010")
            issues = Counter()
            with readable_bundles(list(bundles.values()), None, game, issues) as opened:
                self.assertEqual(opened, [(bundles[plain], first)])
            self.assertEqual(issues, {"需要本机转换器": 1})
            self.assertEqual(second.read_bytes(), b"NKAB\0\0\0")

    def test_generated_artwork_is_used_instead_of_legacy_directories(self):
        with TemporaryDirectory() as temp:
            app = Path(temp)
            key = "a" * 24
            target = resource_cache(app) / key / "game_assets" / "current"
            names = {"c010": {"characterId": "c010", "gameName": "拉毗", "searchAliases": ["拉毗"],
                              "variants": []}}
            assets = StaticAssets(target, names)
            for family, name in (
                ("icons-char-mi(hd)", "mi_c010_00_s"),
                ("icons-equip(hd)", "icn_equipment_head_attacker_t9_3"),
            ):
                bundle = Bundle("c" * 32, family, "", app, False)
                assets.collect(bundle, [Sprite(name)])
            counts = assets.finish()
            self.assertEqual(counts["角色头像"], 1)
            self.assertEqual(counts["装备图标"], 1)
            write_json(resource_cache(app) / "settings.json", {"library": key})
            self.assertTrue(GalleryArtwork(app).for_role("拉毗", {}).is_file())
            self.assertEqual([icon.name for icon in equipment_icons(app)["head"]],
                             ["icn_equipment_head_attacker_t9_3.png"])

            battle = target / "12_角色战斗预览"
            for stamp in ("aabb", "bbcc"):
                (battle / f"c010_00__{stamp}").mkdir(parents=True)
            write_json(battle / "资源映射.json", [
                {"directory": f"c010_00__{stamp}", "characterIdFromCatalog": "c010",
                 "skinVariantFromCatalog": "00", "sources": []}
                for stamp in ("aabb", "bbcc")
            ])
            self.assertEqual(len(standing_costumes(app, "拉毗", battle=True)[0].takes), 2)
            self.assertEqual(standing_costumes(app, "拉毗"), ())
