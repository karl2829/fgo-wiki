#!/usr/bin/env python3
"""从者卡机器契约（单文件、含 CN/JP 两个投影）。

目标：wiki 只有一份实体数据；下游（FGOUID）只读这一个文件，不再分别
解析 CN MD / 读取 servant_cards_jp.json。

产物结构：
{
  "schema_version": 1, "count": 487, "generated_at": "...",
  "source": ["entities/servants", "card-render/build_data.py"],
  "items": {
    "704000": {"regions": {"CN": {...}, "JP": {...}}},
    "406000": {"regions": {"JP": {...}}}
  }
}

用法：python3 scripts/gen_servant_cards.py [--dry]
"""
from __future__ import annotations

import datetime
import importlib.util
import json
import os
import sys
from pathlib import Path

WIKI = Path(os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki")))
CR = WIKI / "card-render"
OUT = WIKI / "data" / "servant_cards.json"
SCHEMA_VERSION = 1
SHRINK_GUARD = 0.90
MANUAL_SERVANTS = {"800100"}   # 玛修多形态手工维护，不自动生成


def load_parser():
    spec = importlib.util.spec_from_file_location("fgo_build_data", CR / "build_data.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    mod.WIKI = WIKI
    mod.ASSETS = CR / "assets"
    return mod


def main() -> int:
    dry = "--dry" in sys.argv
    mod = load_parser()
    ids = set()
    for region in ("CN", "JP"):
        for p in (WIKI / "entities" / "servants" / region).glob("*.md"):
            if p.stem != "index":
                ids.add(p.stem)
    items: dict[str, dict] = {}
    stats = {"CN": 0, "JP": 0}
    fails = []
    for sid in sorted(ids, key=lambda x: int(x) if x.isdigit() else 0):
        if sid in MANUAL_SERVANTS:
            continue
        regions = {}
        for region in ("CN", "JP"):
            if not (WIKI / "entities" / "servants" / region / f"{sid}.md").is_file():
                continue
            try:
                regions[region] = mod.parse_servant(sid, region)
                stats[region] += 1
            except Exception as e:  # noqa: BLE001
                fails.append(f"{sid}/{region}: {type(e).__name__}: {e}")
        if regions:
            items[sid] = {"regions": regions}
    payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": ["entities/servants", "card-render/build_data.py"],
        "count": len(items),
        "counts": {"CN": stats["CN"], "JP": stats["JP"]},
        "items": items,
    }
    print(f"{'✓' if not fails else '✗'} servant_cards: {len(items)} 位"
          f"（CN {stats['CN']} / JP {stats['JP']}）")
    for f in fails[:10]:
        print("  !", f)
    if dry:
        return 1 if fails else 0

    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                   encoding="utf-8")
    tmp.replace(OUT)

    meta_path = WIKI / "data" / "artifacts_meta.json"
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        meta = {"schema_version": 1, "artifacts": {}}
    meta.setdefault("artifacts", {})["servant_cards.json"] = {
        "count": len(items), "counts": payload["counts"],
        "generated_at": payload["generated_at"],
    }
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  → {OUT.relative_to(WIKI)} ({OUT.stat().st_size / 1024 / 1024:.1f}MB)")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
