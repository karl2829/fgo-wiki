#!/usr/bin/env python3
"""从 raw 生成 canonical 从者 MD（单文件、双语、进度、版本对齐）。

流程：raw CN/JP → generate.py 渲染旧版 MD（内存）→ canonical_v2 合并 → entities/servants/{id}.md
不再依赖 entities/servants/{CN,JP} 目录。

用法：
  python3 scripts/gen_canonical_servants.py --dry
  python3 scripts/gen_canonical_servants.py --full
  python3 scripts/gen_canonical_servants.py --ids 704000 406000
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path

WIKI = Path(os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki")))
RAW = WIKI / "raw" / "servants"
OUT = WIKI / "entities" / "servants"
SCHEMA_VERSION = 1
MANUAL = {"800100"}
SHRINK_GUARD = 0.90

# fgo_api_types：本地开发目录 / 环境变量
try:
    import fgo_api_types  # noqa: F401
except ImportError:
    for cand in (os.environ.get("FGO_DEPS"), os.path.expanduser("~/fgo/.deps"),
                 os.path.expanduser("~/fgo/.deps")):
        if cand and Path(cand).is_dir() and cand not in sys.path:
            sys.path.insert(0, cand)

sys.path.insert(0, str(WIKI))
sys.path.insert(0, str(WIKI / "scripts"))
import canonical_v2 as C  # noqa: E402
import servant_dates  # noqa: E402
from jp_translation import (has_translation, load_cache, load_manual,
                            translate_jp_md)  # noqa: E402


def load_generate():
    spec = importlib.util.spec_from_file_location("fgo_generate", WIKI / "generate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    mod.WIKI = str(WIKI)
    return mod


def raw_ids():
    ids = set()
    for region in ("CN", "JP"):
        for p in (RAW / region).glob("*.json"):
            ids.add(p.stem)
    return sorted(ids, key=lambda x: int(x) if x.isdigit() else 0)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--ids", nargs="*")
    a = ap.parse_args()
    gen = load_generate()
    ids = a.ids or raw_ids()
    old_count = len(list(OUT.glob("*.md"))) if OUT.is_dir() else 0
    ok, fails = [], []
    manual_tl, cache_tl = load_manual(), load_cache()
    date_items = servant_dates.load(WIKI)
    for sid in ids:
        if sid in MANUAL:
            continue
        cn_data = jp_data = None
        try:
            p = RAW / "CN" / f"{sid}.json"
            if p.is_file():
                cn_data = json.loads(p.read_text(encoding="utf-8"))
            p = RAW / "JP" / f"{sid}.json"
            if p.is_file():
                jp_data = json.loads(p.read_text(encoding="utf-8"))
            base = jp_data or cn_data or {}
            if int(base.get("collectionNo") or 0) <= 0:
                continue                      # 未实装/数据挖掘占位
            cn_md = jp_md = None
            cn_translated = False
            try:
                if cn_data:
                    cn_md = gen.generate(cn_data)
                if jp_data:
                    jp_md = gen.generate(jp_data)
                if not cn_data and jp_data and jp_md:
                    if has_translation(sid, jp_data, manual=manual_tl, cache=cache_tl):
                        # 在生成后的 JP MD 上替换展示文本：保留生成器的数值/函数配对，
                        # 不使用译文 raw 重跑数值匹配。
                        cn_md = translate_jp_md(jp_md, sid, jp_data,
                                                manual=manual_tl, cache=cache_tl)
                        cn_translated = True
            except Exception:
                # raw 校验失败（少数新版字段缺失）：保留已有 canonical，不覆盖
                out_path = OUT / f"{sid}.md"
                if out_path.is_file():
                    ok.append(sid)
                    continue
                raise
            if not cn_md and not jp_md:
                raise ValueError("canonical 为空")
            md = C.build(sid, cn_md, jp_md,
                         cn_official=bool(cn_data),
                         cn_translated=bool(cn_translated),
                         dates=date_items.get(sid))
            if not md:
                raise ValueError("canonical 为空")
            ok.append(sid)
            if not a.dry:
                OUT.mkdir(parents=True, exist_ok=True)
                (OUT / f"{sid}.md").write_text(md, encoding="utf-8")
        except Exception as e:  # noqa: BLE001
            fails.append(f"{sid}: {type(e).__name__}: {e}")
    print(f"{'✓' if not fails else '✗'} canonical: {len(ok)} 位"
          f"（失败 {len(fails)}，手工 {len(MANUAL)}）")
    for f in fails[:10]:
        print("  !", f)
    if fails:
        return 1
    if not a.ids and old_count and len(ok) + len(MANUAL) < old_count * SHRINK_GUARD:
        print(f"✗ 数量骤降：{len(ok)+len(MANUAL)} < {old_count}×90%")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
