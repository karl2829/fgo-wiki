#!/usr/bin/env python3
"""生成给下游（FGOUID 等）用的「机器契约」数据：data/*.json。

一次解析 raw，两种产物：
  entities/*.md  给人看 —— 由 generate.py / generate_ce.py 负责
  data/*.json    给机器看 —— 本脚本负责（字段稳定、可 diff、可对账）

产物：
  data/ascension.json    按灵基的阵营 / 属性 / 特性（raw 的 ascensionAdd）
  data/servant_cno.json  图鉴编号（raw 的 collectionNo）
  data/ce_names.json     礼装名（raw/craft-essences，含 1~2★）

用法：
  python3 scripts/gen_machine_data.py            # 生成 + 校验 + 写 meta
  python3 scripts/gen_machine_data.py --check    # 只校验现有产物（不写）
  python3 scripts/gen_machine_data.py --force    # 跳过「条数骤降」保护
"""
from __future__ import annotations

import datetime
import glob
import hashlib
import json
import os
import sys

WIKI = os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki"))
RAW_SERVANTS = os.path.join(WIKI, "raw", "servants")
RAW_CE = os.path.join(WIKI, "raw", "craft-essences")
RAW_ATLAS = os.path.join(WIKI, "raw", "atlas")
DATA_DIR = os.path.join(WIKI, "data")
META = os.path.join(DATA_DIR, "artifacts_meta.json")
SCHEMA_VERSION = 1
SHRINK_GUARD = 0.90          # 条数比上次少 10% 以上视为异常

# —— 与 FGOUID/tools/sync_ascension.py 保持同一套映射（改动要两边同步）——
ALIGN = {
    "alignmentLawful": "秩序", "alignmentChaotic": "混沌", "alignmentNeutral": "中立",
    "alignmentGood": "善", "alignmentEvil": "恶", "alignmentBalanced": "中庸",
    "alignmentSummer": "夏", "alignmentMad": "狂", "alignmentInsane": "狂",
}
ATTR = {
    "attributeMan": "人", "attributeSky": "天", "attributeEarth": "地",
    "attributeStar": "星", "attributeBeast": "兽",
}
CLASS = {
    "classSaber": "剑士", "classArcher": "弓兵", "classLancer": "枪兵",
    "classRider": "骑兵", "classCaster": "魔术师", "classAssassin": "暗杀者",
    "classBerserker": "狂战士", "classShielder": "盾兵", "classRuler": "裁定者",
    "classAvenger": "复仇者", "classAlterego": "他人格", "classMooncancer": "月之癌",
    "classForeigner": "降临者", "classPretender": "伪装者", "classBeast": "兽",
    "classGrandCaster": "魔术师",
}
SPECIAL = {
    "livingHuman": "活在当下的人类", "demonicBeastServant": "兽科从者",
    "standardClassServant": "七骑士职阶", "hasCostume": "拥有灵衣之人",
    "divine": "神性", "dragon": "龙", "king": "王",
    "genderFemale": "女性", "genderMale": "男性", "genderUnknown": "不明",
}


def _now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _load_json(path: str):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _raw_files(region: str) -> list[str]:
    return sorted(glob.glob(os.path.join(RAW_SERVANTS, region, "*.json")))


def _sha256(payload: dict) -> str:
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:16]


def _write(name: str, payload: dict) -> str:
    os.makedirs(DATA_DIR, exist_ok=True)
    path = os.path.join(DATA_DIR, name)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return path


# ── 产物：按灵基数据 ─────────────────────────────────────────
def asc_rows(d: dict) -> list[dict]:
    aa = ((d.get("ascensionAdd") or {}).get("individuality") or {}).get("ascension") or {}
    out: list[dict] = []
    for asc, arr in aa.items():
        names = [t.get("name") for t in arr if isinstance(t, dict) and t.get("name")]
        if not names:
            continue
        al = [ALIGN[n] for n in names if n in ALIGN]
        at = [ATTR[n] for n in names if n in ATTR]
        rest = [SPECIAL[n] for n in names if n in SPECIAL]
        rest += [CLASS[n] for n in names if n in CLASS]
        traits = "、".join(dict.fromkeys(al + at + rest))
        out.append({"asc": int(asc), "alignment": "·".join(al), "attribute": "".join(at),
                    "traits": traits})
    return out


def gen_ascension() -> dict:
    items: dict[str, list[dict]] = {}
    for region in ("CN", "JP"):
        for fp in _raw_files(region):
            try:
                d = _load_json(fp)
            except Exception:
                continue
            if int(d.get("collectionNo") or 0) <= 0:
                continue
            rows = asc_rows(d)
            if rows:
                items[str(d.get("id") or os.path.basename(fp)[:-5])] = rows
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": ["raw/servants/CN", "raw/servants/JP"],
        "desc": "按灵基的阵营/属性/特性（Atlas ascensionAdd.individuality）",
        "count": len(items),
        "counts": {"servants": len(items),
                   "rows": sum(len(v) for v in items.values())},
        "items": items,
    }


# ── 产物：图鉴编号 ───────────────────────────────────────────
def gen_servant_cno() -> dict:
    items: dict[str, int] = {}
    # 与 FGOUID 原口径一致：CN 先、JP 覆盖（同 id 时以 JP 为准）
    for region in ("CN", "JP"):
        for fp in _raw_files(region):
            try:
                d = _load_json(fp)
            except Exception:
                continue
            sid, cno = d.get("id"), d.get("collectionNo")
            if sid and cno:
                items[str(sid)] = int(cno)
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": ["raw/servants/CN", "raw/servants/JP"],
        "desc": "内部 id → 图鉴编号（collectionNo）",
        "count": len(items),
        "counts": {"servants": len(items)},
        "items": items,
    }


# ── 产物：礼装名 ─────────────────────────────────────────────
def gen_ce_names() -> dict:
    items: dict[str, str] = {}
    for fp in sorted(glob.glob(os.path.join(RAW_CE, "CN", "*.json"))):
        try:
            d = _load_json(fp)
        except Exception:
            continue
        cid, name = d.get("id"), d.get("name")
        if cid and name:
            items[str(cid)] = str(name)
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": ["raw/craft-essences/CN"],
        "desc": "礼装 id → 名称（含 1~2★；FGOUID 的 ce_names）",
        "count": len(items),
        "counts": {"ces": len(items)},
        "items": items,
    }


# ── 产物：羁绊礼装 ↔ 从者 ───────────────────────────────────
def gen_bond_ce() -> dict | None:
    path = os.path.join(RAW_ATLAS, "basic_equip.json")
    if not os.path.exists(path):
        return None
    data = _load_json(path)
    items: dict[str, dict] = {}
    for it in data or []:
        owner = it.get("bondEquipOwner")
        ce_id = str(it.get("id") or "")
        if owner and ce_id.startswith("93"):
            items[ce_id] = {"svt_id": str(owner), "name": it.get("name") or ""}
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": ["raw/atlas/basic_equip.json"],
        "desc": "羁绊礼装 id → 归属从者（bondEquipOwner）",
        "count": len(items),
        "counts": {"ces": len(items)},
        "items": items,
    }


# ── 产物：游戏 gachaId → 卡池 ───────────────────────────────
def gen_gacha_ids() -> dict | None:
    path = os.path.join(RAW_ATLAS, "nice_gacha.json")
    if not os.path.exists(path):
        return None
    items: dict[str, dict] = {}
    for g in _load_json(path) or []:
        try:
            gid = int(g.get("id") or 0)
        except (TypeError, ValueError):
            continue
        name = str(g.get("name") or "").strip()
        if not gid or not name:
            continue
        items[str(gid)] = {
            "name": name,
            "type": g.get("type") or "",
            "opened_at": int(g.get("openedAt") or 0),
            "closed_at": int(g.get("closedAt") or 0),
            "featured": [int(x) for x in (g.get("featuredSvtIds") or [])],
        }
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": ["raw/atlas/nice_gacha.json"],
        "desc": "游戏 gachaId → 名称/类型/时间/UP 名单（CN）",
        "count": len(items),
        "counts": {"gachas": len(items),
                   "with_featured": sum(1 for v in items.values() if v["featured"])},
        "items": items,
    }


# ── 产物：关卡名 ─────────────────────────────────────────────
def gen_quests() -> dict | None:
    path = os.path.join(RAW_ATLAS, "nice_war.json")
    if not os.path.exists(path):
        return None
    wars = _load_json(path) or []
    rows: dict[int, dict] = {}

    def walk(quests, war_name, war_id):
        for q in quests or []:
            qid = q.get("id")
            if not qid:
                continue
            rows[int(qid)] = {
                "name": str(q.get("name") or ""),
                "type": str(q.get("type") or ""),
                "war": str(war_name or ""),
                "war_id": int(war_id or 0),
            }

    for w in wars:
        name, wid = w.get("longName") or w.get("name") or "", w.get("id") or 0
        walk(w.get("quests"), name, wid)
        for spot in w.get("spots") or []:
            walk(spot.get("quests"), name, wid)
    items = {str(k): v for k, v in rows.items()}
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": ["raw/atlas/nice_war.json"],
        "desc": "关卡 id → 名称/类型/所属 war",
        "count": len(items),
        "counts": {"quests": len(items), "wars": len(wars)},
        "items": items,
    }


# ── 产物：商店名 ─────────────────────────────────────────────
def gen_shops() -> dict | None:
    path = os.path.join(RAW_ATLAS, "nice_shop.json")
    if not os.path.exists(path):
        return None
    items: dict[str, dict] = {}
    for x in _load_json(path) or []:
        try:
            sid = int(x.get("id") or 0)
        except (TypeError, ValueError):
            continue
        if sid:
            items[str(sid)] = {"name": str(x.get("name") or ""),
                              "pay_type": str(x.get("payType") or "")}
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": ["raw/atlas/nice_shop.json"],
        "desc": "商店 id → 名称/支付类型",
        "count": len(items),
        "counts": {"shops": len(items)},
        "items": items,
    }


# ── 产物：礼装区服/名称（校验羁绊礼装国服/日服用）──────────
def gen_ce_regions() -> dict:
    items: dict[str, dict] = {}
    for region, key in (("CN", "name_cn"), ("JP", "name_jp")):
        for fp in sorted(glob.glob(os.path.join(RAW_CE, region, "*.json"))):
            try:
                d = _load_json(fp)
            except Exception:
                continue
            cid = d.get("id")
            if not cid:
                continue
            name = str(d.get("name") or "")
            if not name:
                continue
            items.setdefault(str(cid), {})[key] = name
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": ["raw/craft-essences/CN", "raw/craft-essences/JP"],
        "desc": "礼装 id → 国服/日服名称（有 CN 名 = 国服已实装）",
        "count": len(items),
        "counts": {"ces": len(items),
                   "cn": sum(1 for v in items.values() if v.get("name_cn")),
                   "jp": sum(1 for v in items.values() if v.get("name_jp"))},
        "items": items,
    }


# ── 校验 ─────────────────────────────────────────────────────
def validate(name: str, payload: dict, prev: dict, force: bool) -> list[str]:
    errs: list[str] = []
    if payload.get("schema_version") != SCHEMA_VERSION:
        errs.append(f"{name}: schema_version 不是 {SCHEMA_VERSION}")
    items = payload.get("items")
    if not isinstance(items, dict) or not items:
        errs.append(f"{name}: items 为空或不是对象")
        return errs
    if int(payload.get("count") or -1) != len(items):
        errs.append(f"{name}: count={payload.get('count')} 与 items={len(items)} 不一致")
    for k, v in list(items.items())[:2000]:
        if not k:
            errs.append(f"{name}: 出现空 key")
            break
        if name == "ascension":
            if not isinstance(v, list) or not v:
                errs.append(f"{name}: {k} 没有灵基行")
                break
            for row in v:
                if not {"asc", "alignment", "attribute", "traits"} <= set(row):
                    errs.append(f"{name}: {k} 灵基行缺字段 {row}")
                    break
        elif not v:
            errs.append(f"{name}: {k} 值为空")
            break
    if not force and prev:
        old = int(prev.get("count") or 0)
        if old and len(items) < old * SHRINK_GUARD:
            errs.append(f"{name}: 条数从 {old} 掉到 {len(items)}（>10%），疑似抓空")
    return errs


def load_meta() -> dict:
    try:
        return _load_json(META)
    except Exception:
        return {}


def save_meta(meta: dict) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = META + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    os.replace(tmp, META)


def main() -> int:
    check_only = "--check" in sys.argv
    force = "--force" in sys.argv
    if not os.path.isdir(RAW_SERVANTS):
        print(f"✗ raw 不存在：{RAW_SERVANTS}")
        return 1

    builders = {
        "ascension.json": gen_ascension,
        "servant_cno.json": gen_servant_cno,
        "ce_names.json": gen_ce_names,
        "bond_ce.json": gen_bond_ce,
        "gacha_ids.json": gen_gacha_ids,
        "quests.json": gen_quests,
        "shops.json": gen_shops,
        "ce_regions.json": gen_ce_regions,
    }
    meta = load_meta()
    artifacts = meta.get("artifacts") or {}
    failed = False

    for name, fn in builders.items():
        if check_only:
            path = os.path.join(DATA_DIR, name)
            if not os.path.exists(path):
                print(f"✗ {name} 不存在")
                failed = True
                continue
            payload = _load_json(path)
        else:
            payload = fn()
            if payload is None:
                print(f"! {name}: 缺 raw/atlas 导出，跳过（保留旧产物；先跑 fetch_atlas_exports.py）")
                continue
        errs = validate(name, payload, artifacts.get(name) or {}, force)
        info = payload.get("counts") or {}
        print(f"{'✓' if not errs else '✗'} {name}: count={payload.get('count')} {info}")
        for e in errs:
            print("  !", e)
            failed = True
        if errs:
            continue
        if not check_only:
            _write(name, payload)
            artifacts[name] = {
                "count": payload.get("count"),
                "counts": info,
                "generated_at": payload.get("generated_at"),
                "sha256": _sha256(payload),
            }
            print(f"  → data/{name}")

    if not check_only:
        save_meta({
            "schema_version": SCHEMA_VERSION,
            "generated_at": _now(),
            "artifacts": artifacts,
        })
        print("  → data/artifacts_meta.json")

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
