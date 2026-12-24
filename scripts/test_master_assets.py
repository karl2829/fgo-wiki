#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""主角素材库回归：清单内全部头像/人物像存在且 assetlib 本地命中（不联网）。"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(os.environ.get("FGO_WIKI") or Path(__file__).resolve().parent.parent)
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import assetlib  # noqa: E402
import fetch_assets  # noqa: E402


class TestMasterAssets(unittest.TestCase):
    def test_manifest_ids(self):
        ids = fetch_assets._master_asset_ids()
        self.assertEqual(len(ids["MasterFace"]), 42)
        self.assertEqual(len(ids["MasterFigure"]), 40)

    def test_all_master_assets_present(self):
        ids = fetch_assets._master_asset_ids()
        for folder, (kind, _prefixes) in fetch_assets.MASTER_KINDS.items():
            for name in ids[folder]:
                p = ROOT / "assets" / "masters" / f"{kind}_{name}.png"
                self.assertTrue(p.is_file(), p)
                self.assertEqual(p.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")

    def test_assetlib_local_hits(self):
        self.assertEqual(assetlib.master_face("equip00001").name, "face_equip00001.png")
        self.assertEqual(assetlib.master_face("image00181").name, "face_image00181.png")
        self.assertEqual(assetlib.master_figure("equip00002").name, "figure_equip00002.png")
        self.assertIsNone(assetlib.master_figure("image00181"))
        self.assertIsNone(assetlib.master_face("../bad"))


if __name__ == "__main__":
    unittest.main()
