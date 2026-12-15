#!/usr/bin/env python3
"""羁绊加成礼装的「达标从者名单」（Mooncell 校订）→ data/bond_bonus_svt.json。

为什么要校订：fgo-wiki 的特性页 / 本地 traits 会漏掉「只有穿灵衣才追加的特性」，
所以以 Mooncell 的特性页表格为准（每张礼装声明它对应的页面，可多个，取并集）。

产物结构（给 FGOUID 读，只含「图鉴编号」，名称/职阶/星级由 FGOUID 本地补齐）：
{
  "schema_version": 1,
  "generated_at": "...",
  "counts": {"ces": 8, "svts": 1234},
  "items": {"1949": {"pages": ["特性：兽科从者"], "cnos": [1, 2, ...]}, ...},
  "name_extra": {"2509": ["所罗门"]}
}

用法：
  python3 scripts/gen_bond_bonus_data.py [--dry]
"""
from __future__ import annotations

import datetime
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

WIKI = os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki"))
DATA_DIR = os.path.join(WIKI, "data")
ARTIFACT = os.path.join(DATA_DIR, "bond_bonus_svt.json")
META = os.path.join(DATA_DIR, "artifacts_meta.json")
SCHEMA_VERSION = 1
SHRINK_GUARD = 0.90
UA = "Mozilla/5.0 (compatible; fgo-wiki/1.0)"

# 礼装 ce_no → Mooncell 页面标题（多个页取并集）
CE_PAGES: dict[str, list[str]] = {
    "1949": ["特性：兽科从者"],
    "2020": ["特性：活在当下的人类"],
    "2052": ["属性：秩序·善"],
    "2209": ["特性：持有灵衣之人"],
    "2233": ["特性：秩序的女性"],
    "2437": ["属性：恶", "副属性：星"],
    "2509": ["特性：混沌且七骑士"],
    "2583": ["属性：中立"],
}
# 条件里点名的从者（不在特性页里）
CE_NAME_EXTRA: dict[str, list[str]] = {"2509": ["所罗门"]}

# Mooncell 人工页已核实错误：2026-12 校准发现「副属性：星」页把
# #413 苍崎青子误列为星属性（Mooncell 人物页/副属性:人页和 Atlas raw 均为「人」）。
# 这里显式剔除；其余页面以 raw 逐形态数据为准，名单只做校验。
MOONCELL_EXCLUDE_CNOS: dict[str, set[int]] = {"2437": {413}}


def _now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def fetch_held_cnos(title: str) -> list[int]:
    """抓页面上第一个 tabber（「持有该…的从者」）表格里的图鉴编号。"""
    url = "https://fgo.wiki/w/" + urllib.parse.quote(title)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=45) as r:
        html = r.read().decode("utf-8", "ignore")
    marks = [m.start() for m in re.finditer(r'id="tabber-[^"]+"', html)
             if not m.group(0).endswith('-label"')]
    if not marks:
        return []
    seg = html[marks[0]:marks[1]] if len(marks) > 1 else html[marks[0]:]
    return sorted({int(x) for x in re.findall(r"Servant(\d{3})\.jpg", seg)})


def main() -> int:
    dry = "--dry" in sys.argv
    items: dict[str, dict] = {}
    failed = 0
    for ce_no, pages in CE_PAGES.items():
        ids: set[int] = set()
        for title in pages:
            try:
                got = fetch_held_cnos(title)
            except Exception as e:  # noqa: BLE001
                print(f"  ✗ {ce_no} {title}: {type(e).__name__}: {e}")
                failed += 1
                continue
            print(f"  {ce_no} {title} → {len(got)} 位")
            ids |= set(got)
            time.sleep(0.5)
        excl = MOONCELL_EXCLUDE_CNOS.get(ce_no, set())
        if excl:
            ids -= excl
            print(f"  已剔除 Mooncell 校准错误：{sorted(excl)}")
        if ids:
            items[ce_no] = {"pages": pages, "cnos": sorted(ids)}

    payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": ["mooncell: 特性/属性页"],
        "desc": "羁绊加成礼装 → 达标从者的图鉴编号（Mooncell 校订）",
        "count": len(items),
        "counts": {"ces": len(items), "svts": sum(len(v["cnos"]) for v in items.values())},
        "items": items,
        "name_extra": CE_NAME_EXTRA,
    }

    # 校验：每张礼装至少一个图鉴号；条数骤降保护
    errs = []
    if not items:
        errs.append("没有任何礼装数据")
    for ce_no, v in items.items():
        if not v.get("cnos"):
            errs.append(f"{ce_no} 没有达标从者")
    prev = {}
    try:
        prev = json.load(open(META, encoding="utf-8")).get("artifacts", {}).get(
            "bond_bonus_svt.json", {})
    except Exception:
        pass
    old = int(prev.get("count") or 0)
    if old and len(items) < old * SHRINK_GUARD:
        errs.append(f"条数从 {old} 掉到 {len(items)}（>10%），疑似抓空")
    print(("✓" if not errs else "✗") + f" bond_bonus_svt: {len(items)} 张礼装 / "
          f"{payload['counts']['svts']} 位从者")
    for e in errs:
        print("  !", e)
    if errs or dry:
        return 1 if errs else 0

    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = ARTIFACT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ARTIFACT)
    print(f"  → data/bond_bonus_svt.json")

    # 更新对账用 meta
    meta = {}
    try:
        meta = json.load(open(META, encoding="utf-8"))
    except Exception:
        meta = {"schema_version": SCHEMA_VERSION, "artifacts": {}}
    meta.setdefault("artifacts", {})["bond_bonus_svt.json"] = {
        "count": len(items),
        "counts": payload["counts"],
        "generated_at": payload["generated_at"],
    }
    meta["generated_at"] = _now()
    tmp = META + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    os.replace(tmp, META)
    print(f"  → data/artifacts_meta.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
