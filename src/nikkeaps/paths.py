"""Resolve package resources and user files in source and portable runs."""

from pathlib import Path
import sys


PACKAGE_ROOT = Path(__file__).resolve().parent
OCR_RESOURCES = PACKAGE_ROOT / "resources" / "ocr"
APP_ICON = PACKAGE_ROOT / "resources" / "branding" / "nikkeaps.png"
WORKBOOK_TEMPLATE = "练度模板.xlsx"


def application_root():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    source = PACKAGE_ROOT.parent
    if source.name == "src" and (source.parent / "pyproject.toml").is_file():
        return source.parent
    return Path.cwd()


def preview_directories(root, name):
    """Locate local asset folders in the app directory or its ancestors."""
    if name == "game_assets":
        from .media.game_source import current_asset_library

        imported = current_asset_library(root)
        if imported is not None:
            return (imported,)
    ancestors = (root, *root.parents)
    candidates = (base / name for parent in ancestors for base in (parent, parent / "outputs"))
    return tuple(dict.fromkeys(path for path in candidates if path.is_dir()))
