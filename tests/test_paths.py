from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from nikkeaps.extraction.ocr_fast import FastEquipmentOCR
from nikkeaps.paths import WORKBOOK_TEMPLATE, application_root


class SourceResourceTests(unittest.TestCase):
    def test_default_workbook_is_resolved_from_the_project(self):
        project = Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as folder, chdir(folder):
            self.assertEqual(application_root(), project)
            self.assertTrue((application_root() / WORKBOOK_TEMPLATE).is_file())

    def test_ocr_templates_load_from_package_resources(self):
        ocr = FastEquipmentOCR(None, None)
        templates = (ocr.anchor, ocr.tier9, ocr.empty_ref, *ocr.slot_refs,
                     *ocr.empty_slots, *ocr.empty_slots_full)
        self.assertTrue(all(template is not None and template.size for template in templates))
