#!/usr/bin/env python3
"""生成「待强化」清单 → data/strengthenings.json。

口径：比较同一从者的 CN/JP raw，若某技能/宝具在日服有更高 priority 的版本
（= 日服已开强化本、国服还没开），就记一条「待强化」。

产物：
{
  "schema_version": 1, "count": 待强化从者数,
  "items": {
    "401800": {
      "name_cn": "...", "name_jp": "...", "cno": 123, "class": "archer", "rarity": 5,
      "pending": [
        {"kind": "skill", "num": 2, "name_cn": "...", "name_jp": "...",
         "quest_id": 94154203, "before": {...}, "after": {...}}
      ]
    }
  }
}

用法：
  python3 scripts/gen_strengthenings.py [--dry]
"""
from __future__ import annotations

import datetime
import glob
import json
import os
import sys
import time
import urllib.request

WIKI = os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki"))
RAW = os.path.join(WIKI, "raw", "servants")
DATA_DIR = os.path.join(WIKI, "data")
ARTIFACT = os.path.join(DATA_DIR, "strengthenings.json")
META = os.path.join(DATA_DIR, "artifacts_meta.json")
SCHEMA_VERSION = 1
SHRINK_GUARD = 0.90
QUEST_API = "https://api.atlasacademy.io/nice/JP/quest/{qid}"
QUEST_CACHE = os.path.join(WIKI, "raw", "atlas", "quests_JP")
UA = "fgo-wiki-updater"


def _now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _load(path: str):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _versions(entries, key="skills"):
    """技能：同一 num 的多个版本（强化前后各一条）。返回 {num: [version, ...]}"""
    out: dict[int, list[dict]] = {}
    for e in entries or []:
        num = int(e.get("num") or 0)
        out.setdefault(num, []).append(e)
    for v in out.values():
        v.sort(key=lambda x: int(x.get("priority") or 0))
    return out


def _np_versions(d):
    """宝具：同一 num 下可能有多个形态（玛修），靠「强化关卡」过滤区分。"""
    out: dict[int, list[dict]] = {}
    for n in d.get("noblePhantasms") or []:
        num = int(n.get("num") or 0)
        vs = n.get("npSvts") or [n]
        out.setdefault(num, []).extend(vs)
    for v in out.values():
        v.sort(key=lambda x: int(x.get("priority") or 0))
    return out


def _brief(e: dict) -> dict:
    return {
        "name": e.get("name") or "",
        "detail": e.get("detail") or "",
        "rank": e.get("rank") or "",
        "cd": "→".join(str(x) for x in (e.get("coolDown") or [])),
    }


def _quest_info(qid: int) -> dict:
    """强化本信息（日服）：名称/开放时间。raw 缓存，quest 数据不会变。"""
    if not qid:
        return {}
    os.makedirs(QUEST_CACHE, exist_ok=True)
    path = os.path.join(QUEST_CACHE, f"{qid}.json")
    data = None
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            data = None
    if data is None:
        try:
            req = urllib.request.Request(QUEST_API.format(qid=qid), headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read()
            data = json.loads(raw)
            with open(path, "wb") as f:
                f.write(raw)
        except Exception:
            return {}
        time.sleep(0.25)
    name = str(data.get("name") or "")
    # 日文「強化クエスト」→ 中文「强化关卡」，从者名保留
    name_cn = name.replace("強化クエスト", "强化关卡").replace("クエスト", "关卡")
    ts = int(data.get("openedAt") or 0)
    opened = ""
    if ts:
        opened = datetime.datetime.fromtimestamp(ts, datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y-%m-%d")
    return {"quest_name": name_cn, "quest_name_jp": name, "opened_at": ts,
            "opened_date": opened, "quest_type": str(data.get("type") or "")}


def diff_one(cn: dict, jp: dict) -> list[dict]:
    """返回这个从者「日服已强化、国服没有」的条目。"""
    out: list[dict] = []
    for kind, getter in (("skill", lambda d: _versions(d.get("skills"))),
                         ("np", _np_versions)):
        cv, jv = getter(cn), getter(jp)
        for num in sorted(set(jv) & set(cv)):
            c_versions, j_versions = cv[num], jv[num]
            c_max = int(c_versions[-1].get("priority") or 0)
            j_max = int(j_versions[-1].get("priority") or 0)
            if j_max > c_max:
                before, after = c_versions[-1], j_versions[-1]
                qid = int(after.get("condQuestId") or 0)
                qi = _quest_info(qid) if qid else {}
                qname = str(qi.get("quest_name_jp") or "")
                # 只认「强化关卡」；玛修那种主线/幕间 quest 不算（避免误报）
                if "強化" not in qname and "强化" not in qname and qi.get("quest_type") != "strengthen":
                    continue
                out.append({
                    "kind": kind,
                    "num": num,
                    "name_cn": before.get("name") or "",
                    "name_jp": after.get("name") or "",
                    "quest_id": qid,
                    "before": _brief(before),
                    "after": _brief(after),
                    **_quest_info(qid),
                })
    return out


def main() -> int:
    dry = "--dry" in sys.argv
    items: dict[str, dict] = {}
    scanned = 0
    for fp in sorted(glob.glob(os.path.join(RAW, "CN", "*.json"))):
        sid = os.path.basename(fp)[:-5]
        jp_fp = os.path.join(RAW, "JP", f"{sid}.json")
        if not os.path.exists(jp_fp):
            continue
        cn, jp = _load(fp), _load(jp_fp)
        if not cn or not jp:
            continue
        if int(cn.get("collectionNo") or 0) <= 0:
            continue
        scanned += 1
        pending = diff_one(cn, jp)
        if not pending:
            continue
        items[sid] = {
            "name_cn": cn.get("name") or "",
            "name_jp": jp.get("name") or "",
            "cno": int(cn.get("collectionNo") or 0),
            "class": str(cn.get("className") or ""),
            "rarity": int(cn.get("rarity") or 0),
            "pending": pending,
        }

    payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": ["raw/servants/CN", "raw/servants/JP"],
        "desc": "待强化：日服已开强化本、国服尚未开的技能/宝具",
        "count": len(items),
        "counts": {"servants": len(items), "scanned": scanned,
                   "rows": sum(len(v["pending"]) for v in items.values())},
        "items": items,
    }
    prev = {}
    try:
        prev = json.load(open(META, encoding="utf-8")).get("artifacts", {}).get(
            "strengthenings.json", {})
    except Exception:
        pass
    old = int(prev.get("count") or 0)
    errs = []
    if scanned == 0:
        errs.append("没有扫到任何从者（raw 缺失？）")
    if old and len(items) < old * SHRINK_GUARD:
        errs.append(f"待强化从者数从 {old} 掉到 {len(items)}（>10%），疑似抓空")
    print(("✓" if not errs else "✗") + f" strengthenings: {len(items)} 位待强化 / "
          f"{payload['counts']['rows']} 条（扫描 {scanned}）")
    for e in errs:
        print("  !", e)
    if errs or dry:
        return 1 if errs else 0

    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = ARTIFACT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ARTIFACT)
    print("  → data/strengthenings.json")

    meta = {}
    try:
        meta = json.load(open(META, encoding="utf-8"))
    except Exception:
        meta = {"schema_version": SCHEMA_VERSION, "artifacts": {}}
    meta.setdefault("artifacts", {})["strengthenings.json"] = {
        "count": len(items), "counts": payload["counts"], "generated_at": payload["generated_at"],
    }
    meta["generated_at"] = _now()
    tmp = META + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    os.replace(tmp, META)
    print("  → data/artifacts_meta.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
