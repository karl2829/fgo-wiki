#!/usr/bin/env python3
"""下载 FGOUID 需要的 Atlas 导出（war / shop / gacha / basic_equip），落到 raw/atlas/。

只做「下载 + 缓存」，不解析；解析在 ``scripts/gen_machine_data.py``。
缓存 20 小时内不重复下载（``--force`` 强制）。

用法：
  python3 scripts/fetch_atlas_exports.py [--force]
"""
from __future__ import annotations

import json
import os
import time
import urllib.request

WIKI = os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki"))
DEST = os.path.join(WIKI, "raw", "atlas")
UA = {"User-Agent": "fgo-wiki/1.0"}
MAX_AGE = 20 * 3600

EXPORTS = {
    "nice_war": "https://api.atlasacademy.io/export/CN/nice_war.json",
    "nice_shop": "https://api.atlasacademy.io/export/CN/nice_shop.json",
    "nice_gacha": "https://api.atlasacademy.io/export/CN/nice_gacha.json",
    "basic_equip": "https://api.atlasacademy.io/export/CN/basic_equip.json",
}


def main() -> int:
    force = "--force" in __import__("sys").argv
    os.makedirs(DEST, exist_ok=True)
    failed = 0
    for name, url in EXPORTS.items():
        path = os.path.join(DEST, f"{name}.json")
        if not force and os.path.exists(path):
            age = time.time() - os.path.getmtime(path)
            if age < MAX_AGE:
                print(f"  ✓ {name}.json 已存在（{age / 3600:.1f} 小时前）")
                continue
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=300) as r:
                blob = r.read()
            # 先验证是合法 JSON 再落盘，避免把错误页写进去
            json.loads(blob)
            with open(path + ".part", "wb") as f:
                f.write(blob)
            os.replace(path + ".part", path)
            print(f"  ↓ {name}.json ({len(blob) / 1024 / 1024:.1f}MB)")
        except Exception as e:  # noqa: BLE001
            print(f"  ✗ {name}.json 下载失败：{type(e).__name__}: {e}")
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
