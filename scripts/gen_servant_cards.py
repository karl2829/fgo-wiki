#!/usr/bin/env python3
"""从者卡机器契约（单文件、CN/JP 两个投影）。

来源：raw CN/JP → generate.py 渲染旧版 MD（内存）→ card-render 解析器 → JSON。
不再依赖 entities/servants/{CN,JP} 目录。

产物：data/servant_cards.json
  {schema_version, count, items: {sid: {regions: {CN: model, JP: model}}}}
玛修 800100 手工维护，不自动生成。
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
MANUAL_SERVANTS = {"800100"}

try:
    import fgo_api_types  # noqa: F401
except ImportError:
    for cand in (os.environ.get("FGO_DEPS"), os.path.expanduser("~/fgo/.deps"),
                 "/home/user/fgo/.deps"):
        if cand and Path(cand).is_dir() and cand not in sys.path:
            sys.path.insert(0, cand)

sys.path.insert(0, str(WIKI))


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def main() -> int:
    gen = load_module("fgo_generate", WIKI / "generate.py")
    gen.WIKI = str(WIKI)
    bd = load_module("fgo_build_data", CR / "build_data.py")
    bd.WIKI = WIKI
    bd.ASSETS = CR / "assets"

    old = {}
    if OUT.is_file():
        try:
            old = json.loads(OUT.read_text(encoding="utf-8")).get("items") or {}
        except Exception:
            old = {}
    ids = set()
    for region in ("CN", "JP"):
        for p in (WIKI / "raw" / "servants" / region).glob("*.json"):
            ids.add(p.stem)
    items, stats, fails = {}, {"CN": 0, "JP": 0}, []
    for sid in sorted(ids, key=lambda x: int(x) if x.isdigit() else 0):
        if sid in MANUAL_SERVANTS:
            continue
        regions = {}
        for region in ("CN", "JP"):
            fp = WIKI / "raw" / "servants" / region / f"{sid}.json"
            if not fp.is_file():
                continue
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
                if int(data.get("collectionNo") or 0) <= 0:
                    continue
                try:
                    md = gen.generate(data)
                    regions[region] = bd.parse_servant(sid, region, md)
                except Exception:
                    # raw 校验失败：沿用上一次契约里的模型，等 raw 刷新
                    prev = ((old.get(sid) or {}).get("regions") or {}).get(region)
                    if prev:
                        regions[region] = prev
                    else:
                        raise
                stats[region] += 1
            except Exception as e:  # noqa: BLE001
                fails.append(f"{sid}/{region}: {type(e).__name__}: {str(e).splitlines()[0][:100]}")
        if regions:
            items[sid] = {"regions": regions}

    payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": ["raw/servants", "generate.py", "card-render/build_data.py"],
        "count": len(items),
        "counts": stats,
        "items": items,
    }
    print(f"{'✓' if not fails else '✗'} servant_cards: {len(items)} 位"
          f"（CN {stats['CN']} / JP {stats['JP']}，失败 {len(fails)}）")
    for f in fails[:8]:
        print("  !", f)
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
        "count": len(items), "counts": stats, "generated_at": payload["generated_at"]}
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  → {OUT.relative_to(WIKI)} ({OUT.stat().st_size / 1024 / 1024:.1f}MB)")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
