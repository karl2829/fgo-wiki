#!/usr/bin/env python3
"""生成日服从者卡模型 → data/servant_cards_jp.json（FGOUID 日服数据切换用）。

复用 card-render 的解析器，按 region="JP" 读日服 MD（技能/宝具是日文原文）。
产物结构：{schema_version, count, items: {svt_id: 卡片模型}}

用法：
  python3 scripts/gen_cards_jp.py [--dry]
"""
from __future__ import annotations

import datetime
import glob
import importlib.util
import json
import os
import sys
from pathlib import Path

WIKI = Path(os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki")))
DATA_DIR = WIKI / "data"
ARTIFACT = DATA_DIR / "servant_cards_jp.json"
META = DATA_DIR / "artifacts_meta.json"
SCHEMA_VERSION = 1
SHRINK_GUARD = 0.90


def _now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _load_card_render():
    path = WIKI / "card-render" / "build_data.py"
    spec = importlib.util.spec_from_file_location("wiki_card_render", str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.WIKI = WIKI                     # 模块里默认 ~/fgo-wiki，这里显式指向
    return mod


def main() -> int:
    dry = "--dry" in sys.argv
    mod = _load_card_render()
    items: dict[str, dict] = {}
    fails = 0
    for md in sorted(glob.glob(str(WIKI / "entities" / "servants" / "JP" / "*.md"))):
        sid = os.path.basename(md)[:-3]
        if not sid.isdigit():
            continue
        try:
            model = mod.parse_servant(sid, "JP")
        except Exception as e:  # noqa: BLE001
            fails += 1
            print(f"  ✗ {sid}: {type(e).__name__}: {e}")
            continue
        items[sid] = model

    payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": ["entities/servants/JP"],
        "desc": "日服从者卡模型（技能/宝具为日文原文）",
        "count": len(items),
        "counts": {"servants": len(items), "failed": fails},
        "items": items,
    }
    prev = {}
    try:
        prev = json.load(open(META, encoding="utf-8")).get("artifacts", {}).get(
            "servant_cards_jp.json", {})
    except Exception:
        pass
    old = int(prev.get("count") or 0)
    errs = []
    if not items:
        errs.append("没有生成任何日服卡模型")
    if old and len(items) < old * SHRINK_GUARD:
        errs.append(f"条数从 {old} 掉到 {len(items)}（>10%），疑似抓空")
    print(("✓" if not errs else "✗") + f" servant_cards_jp: {len(items)} 位（失败 {fails}）")
    for e in errs:
        print("  !", e)
    if errs or dry:
        return 1 if errs else 0

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = str(ARTIFACT) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    os.replace(tmp, ARTIFACT)
    print(f"  → data/servant_cards_jp.json ({ARTIFACT.stat().st_size / 1024 / 1024:.1f}MB)")

    meta = {}
    try:
        meta = json.load(open(META, encoding="utf-8"))
    except Exception:
        meta = {"schema_version": SCHEMA_VERSION, "artifacts": {}}
    meta.setdefault("artifacts", {})["servant_cards_jp.json"] = {
        "count": len(items), "counts": payload["counts"], "generated_at": payload["generated_at"],
    }
    meta["generated_at"] = _now()
    tmp = str(META) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    os.replace(tmp, META)
    print("  → data/artifacts_meta.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
