#!/usr/bin/env python3
"""生成给下游（FGOUID 等）用的「机器契约」数据：data/*.json。

一次解析 raw，两种产物：
  entities/*.md  给人看 —— 由 generate.py / generate_ce.py 负责
  data/*.json    给机器看 —— 本脚本负责（字段稳定、可 diff、可对账）

产物：
  data/ascension.json    按战斗形象的阵营 / 属性 / 特性（raw 的 ascensionAdd + costume + 属性覆盖）
  data/servant_cno.json  图鉴编号（raw 的 collectionNo）
  data/ce_names.json     礼装名（raw/craft-essences，含 1~2★）

用法：
  python3 scripts/gen_machine_data.py            # 生成 + 校验 + 写 meta
  python3 scripts/gen_machine_data.py --check    # 只校验现有产物（不写）
  python3 scripts/gen_machine_data.py --force    # 跳过「条数骤降」保护
"""
from __future__ import annotations

import collections
import datetime
import glob
import hashlib
import json
import os
import re
import sys
import unicodedata

WIKI = os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki"))
RAW_SERVANTS = os.path.join(WIKI, "raw", "servants")
RAW_CE = os.path.join(WIKI, "raw", "craft-essences")
RAW_ATLAS = os.path.join(WIKI, "raw", "atlas")
OVERRIDES_DIR = os.path.join(WIKI, "overrides")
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
    "attributeHuman": "人", "attributeMan": "人", "attributeSky": "天",
    "attributeEarth": "地", "attributeStar": "星", "attributeBeast": "兽",
}
# raw 的 ascensionAdd.attribute / 顶层 attribute 使用的英文值 → 中文属性
ATTR_BY_VALUE = {
    "human": "人", "man": "人", "sky": "天", "earth": "地",
    "star": "星", "beast": "兽",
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
    "livingHuman": "活在当下的人类",
    "havingAnimalsCharacteristics": "兽科从者",
    "demonicBeastServant": "魔兽型从者",
    "standardClassServant": "七骑士职阶",
    "hasCostume": "持有灵衣之人",
    "divine": "神性", "dragon": "龙", "king": "王",
    "genderFemale": "女性", "genderMale": "男性", "genderUnknown": "不明",
}

# 灵衣登记表（data/costumes.json）里少数从者名与 canonical 名不同；按 cno 显式映射
# 2026-12 已核对：Mooncell 灵衣一览 = 150 件，raw JP canonical 110 位有灵衣。
COSTUME_SERVANT_BY_CNO = {
    1: "玛修·基列莱特", 23: "美杜莎", 25: "爱德华·蒂奇", 38: "库·丘林(Caster)",
    121: "兰斯洛特(Saber)", 145: "吉尔伽美什(Caster)", 156: "新宿的Archer",
    159: "新宿的Assassin", 171: "黄金国的Berserker", 220: "BB(SSR)",
    235: "李书文(Assassin)", 253: "莱昂纳多·达·芬奇(Rider)",
    261: "宫本武藏(Berserker)", 311: "妖精骑士崔斯坦", 312: "妖精骑士兰斯洛特",
    346: "詹姆斯·莫里亚蒂(Ruler)", 357: "斯卡哈·斯卡蒂(Ruler)",
    388: "克洛伊·冯·爱因兹贝伦(Avenger)", 465: "得墨忒耳",
    481: "哈贝特洛特(Pretender)",
}

# 特殊形态（Mooncell 特性页口径）：
# 亨利·杰基尔＆海德 raw 有 600700（杰基尔）与 600710（海德）两个 svtId；
# 特性页把 600700 基础形态写作「灵基为〔杰基尔〕」，把海德形态/灵衣合并写作
# 「战斗形象「未知灵基11」」。这里显式拼成三个形态，避免把海德形态丢掉。
JEKYLL_SVT_ID = "600700"
JEKYLL_HYDE_SVT_ID = "600710"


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


# ── 产物：按灵基/战斗形象数据 ─────────────────────────────────
def _raw_trait_add(d: dict) -> list[str]:
    """traitAdd：Atlas 的永久/活动追加特性；对所有形态生效，不只基础形态。"""
    out: list[str] = []
    for ta in d.get("traitAdd") or []:
        for t in ta.get("trait") or []:
            if isinstance(t, dict) and t.get("name"):
                out.append(t["name"])
    return list(dict.fromkeys(out))


def _raw_names(d: dict) -> list[str]:
    out = []
    for t in d.get("traits") or []:
        if isinstance(t, dict) and t.get("name"):
            out.append(t["name"])
    return out


def _mapped_form(d: dict, names: list[str], *, attr_override=None,
                 use_top_attr: bool = False, extra_names=()) -> tuple[str, str, str]:
    """把一组 raw trait key 映射成中文特性串，并处理属性覆盖。

    Atlas raw 的 ascensionAdd.attribute 会在个别灵基/灵衣改写属性
    （例如 U-奥尔加玛丽 asc3/4 → 人，响&千键 asc3/4 → 星）；
    ascensionAdd.individuality 里的 attributeStar 可能是旧值，必须先覆盖。
    同时输出「星」和「星属性」两种写法，兼容礼装条件与旧筛选。
    """
    all_names = list(names) + list(extra_names)
    al = list(dict.fromkeys(ALIGN[n] for n in all_names if n in ALIGN))
    at = list(dict.fromkeys(ATTR[n] for n in all_names if n in ATTR))
    if attr_override is not None:
        val = ATTR_BY_VALUE.get(str(attr_override), "")
        at = [val] if val else []
    elif use_top_attr:
        val = ATTR_BY_VALUE.get(str(d.get("attribute")), "")
        at = [val] if val else []
    if not at:
        val = ATTR_BY_VALUE.get(str(d.get("attribute")), "")
        if val:
            at = [val]
    rest = [SPECIAL[n] for n in all_names if n in SPECIAL]
    rest += [CLASS[n] for n in all_names if n in CLASS]
    # 不重复、保持映射顺序；属性词同时输出「X」与「X属性」
    trait_names = al + at + [f"{a}属性" for a in at] + rest
    traits = "、".join(dict.fromkeys(trait_names))
    return "·".join(al), "".join(at), traits


def _mc_costumes():
    """读取 Mooncell 灵衣登记表（data/costumes.json），按从者名分组。"""
    path = os.path.join(DATA_DIR, "costumes.json")
    try:
        data = _load_json(path)
    except Exception:
        return {}
    groups: dict[str, list[dict]] = collections.defaultdict(list)
    for c in data.get("costumes") or []:
        if isinstance(c, dict) and c.get("servant"):
            groups[str(c["servant"])].append(c)
    for k in groups:
        groups[k].sort(key=lambda x: int(x.get("order") or 0))
    return groups


def _norm_name(s: str) -> str:
    s = unicodedata.normalize("NFKC", str(s or ""))
    return "".join(s.split())


def _clean_label(s: str) -> str:
    return str(s or "").replace("<br>", "").replace("<br/>", "").replace("<br />", "").strip()


def _raw_entries():
    """cno → 该图鉴编号的所有 raw 记录（CN/JP 都留，形态以 JP 为准）。"""
    by_cno: dict[int, list[tuple[str, dict]]] = collections.defaultdict(list)
    for region in ("CN", "JP"):
        for fp in _raw_files(region):
            try:
                d = _load_json(fp)
            except Exception:
                continue
            try:
                cno = int(d.get("collectionNo") or 0)
            except (TypeError, ValueError):
                continue
            if cno > 0:
                by_cno[cno].append((region, d))
    return by_cno


def _costume_labels(cno: int, by_cno: dict[int, list[tuple[str, dict]]],
                    mc: dict[str, list[dict]]) -> list[str]:
    if not mc:
        return []
    if cno in COSTUME_SERVANT_BY_CNO:
        key = COSTUME_SERVANT_BY_CNO[cno]
        return [_clean_label(c.get("name")) for c in mc.get(key, [])]
    names = []
    for _, d in by_cno.get(cno, []):
        names += [d.get("name"), d.get("originalName")]
    nmap = {_norm_name(k): k for k in mc}
    for name in names:
        k = nmap.get(_norm_name(name))
        if k:
            return [_clean_label(c.get("name")) for c in mc[k]]
    return []


def _forms_for(d: dict, cno: int, costume_names: list[str]) -> list[dict]:
    """一从者的战斗形象：第1/2/3阶段 + 每个灵衣（Mooncell 名称）。"""
    base = _raw_names(d)
    add = _raw_trait_add(d)
    ind = ((d.get("ascensionAdd") or {}).get("individuality") or {})
    asc = ind.get("ascension") or {}
    cost = ind.get("costume") or {}
    attr = ((d.get("ascensionAdd") or {}).get("attribute") or {})
    asc_attr = attr.get("ascension") or {}
    cost_attr = attr.get("costume") or {}

    forms: list[dict] = []
    # Atlas asc 0→第1阶段，1/2→第2阶段，3/4→第3阶段；同一阶段多行合并
    for stage, keys in ((1, (0,)), (2, (1, 2)), (3, (3, 4))):
        rows: list[tuple[int, list[str]]] = []
        for k in keys:
            arr = asc.get(str(k)) or []
            names = [t.get("name") for t in arr if isinstance(t, dict) and t.get("name")]
            if names:
                rows.append((k, names))
        if rows:
            merged = []
            for _, nms in rows:
                merged += nms
            ov = None
            for k, _ in rows:
                if str(k) in asc_attr:
                    ov = asc_attr[str(k)]
            al, at, tr = _mapped_form(d, merged, attr_override=ov, extra_names=add)
        else:
            # 该阶段没有 ascensionAdd → 沿用基础形态（例如无再临差异从者）
            al, at, tr = _mapped_form(d, base, use_top_attr=True, extra_names=add)
        forms.append({
            "key": f"stage:{stage}", "kind": "stage", "stage": stage,
            "label": f"战斗形象「第{stage}阶段」",
            "alignment": al, "attribute": at, "traits": tr,
        })

    for idx, cid in enumerate(sorted(cost.keys())):
        arr = cost.get(cid) or []
        names = [t.get("name") for t in arr if isinstance(t, dict) and t.get("name")]
        if not names:
            names = base
        ov = cost_attr.get(str(cid))
        al, at, tr = _mapped_form(d, names, attr_override=ov, extra_names=add)
        cname = costume_names[idx] if idx < len(costume_names) else f"灵衣{cid}"
        forms.append({
            "key": f"costume:{cid}", "kind": "costume", "costume_id": int(cid) if str(cid).isdigit() else str(cid),
            "label": f"战斗形象「{cname}」",
            "alignment": al, "attribute": at, "traits": tr,
        })
    return forms


def _jekyll_forms(d700: dict, d710: dict) -> list[dict]:
    """Jekyll/Hyde：Mooncell 特性页用「灵基为〔杰基尔〕」和「未知灵基11」两套特殊形态。"""
    base700 = _raw_names(d700)
    add700 = _raw_trait_add(d700)
    ind700 = ((d700.get("ascensionAdd") or {}).get("individuality") or {})
    cost700 = ind700.get("costume") or {}
    forms = [{
        "key": "special:jekyll", "kind": "special",
        "label": "灵基为〔杰基尔〕",
    }]
    al, at, tr = _mapped_form(d700, base700, use_top_attr=True, extra_names=add700)
    forms[0].update({"alignment": al, "attribute": at, "traits": tr})
    # Jekyll 灵衣 → 小红帽＆大坏狼
    for cid in sorted(cost700):
        arr = cost700.get(cid) or []
        names = [t.get("name") for t in arr if isinstance(t, dict) and t.get("name")] or base700
        al, at, tr = _mapped_form(d700, names, extra_names=add700)
        forms.append({
            "key": f"costume:{cid}", "kind": "costume", "costume_id": int(cid),
            "label": "战斗形象「小红帽＆大坏狼」",
            "alignment": al, "attribute": at, "traits": tr,
        })
    # Hyde：600710 基础 + 600740 灵衣合并；Mooncell 特性页记为「未知灵基11」
    base710 = _raw_names(d710)
    add710 = _raw_trait_add(d710)
    ind710 = ((d710.get("ascensionAdd") or {}).get("individuality") or {})
    cost710 = ind710.get("costume") or {}
    merged = list(base710)
    for arr in cost710.values():
        merged += [t.get("name") for t in arr if isinstance(t, dict) and t.get("name")]
    al, at, tr = _mapped_form(d710, merged, extra_names=add710)
    forms.append({
        "key": "special:hyde", "kind": "special",
        "label": "战斗形象「未知灵基11」",
        "alignment": al, "attribute": at, "traits": tr,
    })
    return forms


def asc_rows(d: dict) -> list[dict]:
    """旧契约（svt_ascension）保留：只有 raw 写了 ascensionAdd 的非空行才输出。"""
    aa = ((d.get("ascensionAdd") or {}).get("individuality") or {}).get("ascension") or {}
    attr = ((d.get("ascensionAdd") or {}).get("attribute") or {}).get("ascension") or {}
    add = _raw_trait_add(d)
    out: list[dict] = []
    for asc, arr in aa.items():
        names = [t.get("name") for t in arr if isinstance(t, dict) and t.get("name")]
        if not names:
            continue
        al, at, traits = _mapped_form(d, names, attr_override=attr.get(str(asc)), extra_names=add)
        out.append({"asc": int(asc), "alignment": al, "attribute": at,
                    "traits": traits})
    return out


def gen_ascension() -> dict:
    """输出 ascension.json（schema 1，新增 forms 字段）。

    items  : 兼容旧 svt_ascension 的 asc 行（0-4，只有 raw 有追加时才列出）
    forms  : 战斗形象表：3 个阶段 + 各灵衣（Mooncell 灵衣名）；含属性覆盖、
             traitAdd、Jekyll/Hyde 特殊形态；供 FGOUID 逐形态匹配/显示。
    """
    by_cno = _raw_entries()
    mc = _mc_costumes()
    items: dict[str, list[dict]] = {}
    forms: dict[str, dict] = {}

    # 旧契约：维持 CN→JP 覆盖、仅列出有 ascensionAdd 非空行的从者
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

    # 战斗形象：每个 canonical cno 取 JP 最新 raw（缺失时 CN），优先 JP 内部 ID
    for cno in sorted(by_cno):
        entries = by_cno[cno]
        chosen_region, d = next(((r, x) for r, x in entries if r == "JP"), entries[0])
        sid = str(d.get("id") or "")
        if not sid:
            continue
        costume_names = _costume_labels(cno, by_cno, mc)
        if sid == JEKYLL_SVT_ID:
            hyde = None
            for _, x in entries:
                if str(x.get("id")) == JEKYLL_HYDE_SVT_ID:
                    hyde = x
                    break
            if hyde is None:
                # JP 目录按 svtId 直接找
                for region in ("JP", "CN"):
                    path = os.path.join(RAW_SERVANTS, region, f"{JEKYLL_HYDE_SVT_ID}.json")
                    if os.path.exists(path):
                        hyde = _load_json(path)
                        break
            if hyde is not None:
                form_list = _jekyll_forms(d, hyde)
            else:
                form_list = _forms_for(d, cno, costume_names)
        else:
            form_list = _forms_for(d, cno, costume_names)
        forms[sid] = {"name": d.get("name") or "", "cno": cno,
                      "region": chosen_region, "forms": form_list}

    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": ["raw/servants/JP（形态以 JP 为准，CN 补缺）", "Mooncell 灵衣一览"],
        "desc": "按战斗形象的阵营/属性/特性（Atlas ascensionAdd + 属性覆盖 + traitAdd + 灵衣）；含 Mooncell 灵衣名与 Jekyll/Hyde 特殊形态",
        "count": len(items),
        "counts": {
            "servants": len(items),
            "rows": sum(len(v) for v in items.values()),
            "form_servants": len(forms),
            "forms": sum(len(v["forms"]) for v in forms.values()),
            "costumes": sum(1 for v in forms.values() for f in v["forms"] if f["kind"] == "costume"),
        },
        "items": items,
        "forms": forms,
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
def load_gacha_available() -> dict[int, list[int]]:
    """特殊池「池内可获得从者」人工补录：{gachaId: [svtId]}。

    数据源 ``overrides/gacha_available.json``，口径见 ``rules/gacha.md``。
    空数组/非法条目跳过，不覆盖 Atlas 的 ``featured``（UP 名单）。
    """
    path = os.path.join(OVERRIDES_DIR, "gacha_available.json")
    if not os.path.exists(path):
        return {}
    out: dict[int, list[int]] = {}
    for key, ids in (_load_json(path) or {}).items():
        try:
            gid = int(key)
        except (TypeError, ValueError):
            continue
        if not isinstance(ids, list) or not ids:
            continue
        vals = set()
        for x in ids:
            try:
                vals.add(int(x))
            except (TypeError, ValueError):
                continue
        if vals:
            out[gid] = sorted(vals)
    return out


def load_gacha_featured() -> dict[int, list[int]]:
    """卡池 UP 名单人工补录：``{gachaId: [svtId]}``。

    数据源 ``overrides/gacha_featured.json``，口径见 ``rules/gacha.md``。
    用于非每日替换池的 Atlas/Mooncell 缺失或不可靠单池；人工名单优先于 Atlas/Mooncell，
    但每日替换池的批量时序文件会再覆盖它。空数组/非法条目跳过。
    """
    path = os.path.join(OVERRIDES_DIR, "gacha_featured.json")
    if not os.path.exists(path):
        return {}
    out: dict[int, list[int]] = {}
    for key, ids in (_load_json(path) or {}).items():
        try:
            gid = int(key)
        except (TypeError, ValueError):
            continue
        if not isinstance(ids, list) or not ids:
            continue
        vals = set()
        for x in ids:
            try:
                vals.add(int(x))
            except (TypeError, ValueError):
                continue
        if vals:
            out[gid] = sorted(vals)
    return out


def load_gacha_daily_schedules() -> dict[int, list[int]]:
    """每日替换池批量逐日 UP 名单，生成文件勿手改。

    数据源 ``overrides/gacha_daily_schedules.json``，口径见 ``rules/gacha.md``。
    每个 gachaId 的 ``featured`` 只对应自身时间窗；空数组代表该池没有 UP 从者
    （例如概念礼装池），不能跳过。
    """
    path = os.path.join(OVERRIDES_DIR, "gacha_daily_schedules.json")
    if not os.path.exists(path):
        return {}
    payload = _load_json(path) or {}
    items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, dict):
        return {}
    out: dict[int, list[int]] = {}
    for key, entry in items.items():
        try:
            gid = int(key)
        except (TypeError, ValueError):
            continue
        raw = entry.get("featured") if isinstance(entry, dict) else entry
        if not isinstance(raw, list):
            continue
        vals = set()
        for x in raw:
            try:
                vals.add(int(x))
            except (TypeError, ValueError):
                continue
        out[gid] = sorted(vals)
    return out


_GACHA_PUNCT = "「」『』“”\"\'（）()[]【】《》<>，,。.！!？?：:；;・·･~～-—–_/\\☆★*"
_GACHA_CLASS_ALIAS = (
    ("grandcaster", "魔术师"), ("alterego", "他人格"), ("mooncancer", "月之癌"),
    ("berserker", "狂战士"), ("assassin", "暗杀者"), ("shielder", "盾兵"),
    ("foreigner", "降临者"), ("pretender", "伪装者"), ("avenger", "复仇者"),
    ("caster", "魔术师"), ("archer", "弓兵"), ("saber", "剑士"),
    ("lancer", "枪兵"), ("rider", "骑兵"), ("ruler", "裁定者"),
    ("beast", "兽"),
)


def _norm_gacha_name(name: str) -> str:
    text = unicodedata.normalize("NFKC", str(name or "")).lower()
    for en, cn in _GACHA_CLASS_ALIAS:
        text = text.replace(en, cn)
    text = re.sub(r"[\s\u3000]+", "", text)
    text = re.sub(r"^复刻[:：]?", "", text)
    text = text.replace("每日替换", "")
    text = text.replace("推荐召唤", "").replace("召唤", "")
    for ch in _GACHA_PUNCT:
        text = text.replace(ch, "")
    return text


def _lcs_len(a: str, b: str) -> int:
    """最长公共子串长度（旧池活动名常与 Mooncell 译名不同，但共享事件关键词）。"""
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    best = 0
    for ca in a:
        cur = [0] * (len(b) + 1)
        for j, cb in enumerate(b, 1):
            if ca == cb:
                cur[j] = prev[j - 1] + 1
                if cur[j] > best:
                    best = cur[j]
        prev = cur
    return best


def _servant_name_map() -> dict[int, str]:
    """内部从者 ID → CN 名称（必要时回退 JP），用于旧池名称里的从者名匹配。"""
    out: dict[int, str] = {}
    for region in ("JP", "CN"):
        for fp in _raw_files(region):
            try:
                d = _load_json(fp)
            except Exception:
                continue
            try:
                sid = int(d.get("id") or 0)
            except (TypeError, ValueError):
                continue
            name = str(d.get("name") or "").strip()
            if sid and name:
                out[sid] = name
    return out


def load_gacha_extra() -> list[dict]:
    """Chaldea 维护的早期国服 gachaId（Atlas CN 导出缺失的 2016～2019 记录）。

    仅补 id/名称/类型/时间；UP 名单不在该文件里，仍走 Mooncell 兜底。
    """
    path = os.path.join(OVERRIDES_DIR, "gacha_extra.json")
    if not os.path.exists(path):
        return []
    data = _load_json(path)
    items = data.get("items") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return []
    type_map = {1: "stone", 7: "chargeStone", 3: "friendPoint", 5: "stone"}
    out: list[dict] = []
    for x in items:
        if not isinstance(x, dict):
            continue
        try:
            gid = int(x.get("id") or 0)
        except (TypeError, ValueError):
            continue
        name = str(x.get("name") or "").strip()
        if not gid or not name:
            continue
        t = x.get("type")
        if isinstance(t, (int, float)):
            t = type_map.get(int(t), "stone")
        out.append({
            "id": gid,
            "name": name,
            "type": str(t or "stone"),
            "openedAt": int(x.get("openedAt") or x.get("opened_at") or 0),
            "closedAt": int(x.get("closedAt") or x.get("closed_at") or 0),
        })
    return out


def _load_game_gacha_rows() -> list[dict]:
    """Atlas CN 游戏卡池 + Chaldea 早期缺失卡池（按 id 去重，Atlas 优先）。"""
    atlas = _load_json(os.path.join(RAW_ATLAS, "nice_gacha.json")) or []
    if not isinstance(atlas, list):
        atlas = []
    rows = [g for g in atlas if isinstance(g, dict)]
    seen = set()
    for g in rows:
        try:
            seen.add(int(g.get("id") or 0))
        except (TypeError, ValueError):
            continue
    for g in load_gacha_extra():
        if int(g["id"]) in seen:
            continue
        rows.append(g)
        seen.add(int(g["id"]))
    return rows


def _mooncell_featured_fallback() -> dict[int, list[int]]:
    """用 Mooncell 旧池 UP 名单补齐 Atlas 缺失的 featured（2016 年起）。

    Atlas CN 导出从 2025 年才有 featuredSvtIds；更早的池只有名称/时间。
    Mooncell 的 raw/gacha/gacha_raw.json 有旧池的推荐召唤从者（图鉴编号），
    这里按「开池日期落在池区间 + 归一化名称相似/卡池名含 UP 从者名」匹配；
    有歧义或匹配不到就留空，不覆盖 Atlas 已有的 featured。
    """
    mc_path = os.path.join(WIKI, "raw", "gacha", "gacha_raw.json")
    raw = _load_json(mc_path) if os.path.exists(mc_path) else None
    if not isinstance(raw, dict):
        return {}
    gachas = raw.get("gachas") or {}
    if not isinstance(gachas, dict):
        return {}

    cno_to_sid: dict[int, int] = {}
    for sid, cno in ((gen_servant_cno() or {}).get("items") or {}).items():
        try:
            cno_to_sid[int(cno)] = int(sid)
        except (TypeError, ValueError):
            continue

    sid_names = {sid: _norm_gacha_name(name)
                 for sid, name in _servant_name_map().items()}
    moon: list[dict] = []
    for key, g in gachas.items():
        if not isinstance(g, dict) or g.get("region") != "CN":
            continue
        sids = g.get("servant_ids") or []
        if not sids:
            continue
        try:
            sd = datetime.datetime.strptime(str(g.get("start_date")), "%Y-%m-%d").date()
            ed = datetime.datetime.strptime(str(g.get("end_date")), "%Y-%m-%d").date()
        except (TypeError, ValueError):
            continue
        mc_sids = []
        for cno in sids:
            try:
                sid = cno_to_sid.get(int(cno))
            except (TypeError, ValueError):
                continue
            if sid:
                mc_sids.append(sid)
        if not mc_sids:
            continue
        featured = sorted(set(mc_sids))
        moon.append({
            "name": str(g.get("name") or ""),
            "nn": _norm_gacha_name(g.get("name")),
            "sd": sd, "ed": ed, "featured": featured,
            "name_norms": [sid_names[s] for s in featured
                           if len(sid_names.get(s) or "") >= 2],
        })

    atlas = _load_game_gacha_rows()
    out: dict[int, list[int]] = {}
    for g in atlas:
        try:
            gid = int(g.get("id") or 0)
            ts = int(g.get("openedAt") or 0)
        except (TypeError, ValueError):
            continue
        if not gid or not ts or g.get("featuredSvtIds"):
            continue
        day = datetime.datetime.fromtimestamp(
            ts, datetime.timezone(datetime.timedelta(hours=8))).date()
        if day.year < 2016:
            continue
        nn = _norm_gacha_name(g.get("name"))
        if not nn:
            continue
        game_bag = ("福袋" in str(g.get("name") or "")
                    or str(g.get("type") or "") == "chargeStone")
        if game_bag:
            # 福袋的各分组名字常只写「上三/下四/额外职阶」，Mooncell 通用
            # 「福袋召唤」名单是全量，硬配会误导；来源已由 chargeStone/福袋识别。
            continue
        cands = []
        for m in moon:
            if not (m["sd"] <= day <= m["ed"]):
                continue
            if game_bag != ("福袋" in str(m.get("name") or "")):
                continue
            mnn = m["nn"]
            if not mnn:
                continue
            # 男性/女性池和普通池是同时开放的独立卡池，名称缺少区分词时不能混配。
            if ("男性" in mnn) != ("男性" in nn):
                continue
            if ("女性" in mnn) != ("女性" in nn):
                continue
            if nn == mnn:
                score = 40.0
            elif nn.startswith(mnn) or mnn.startswith(nn):
                score = 30.0
            else:
                # 旧池名常带「UP 从者名」，Mooncell 池名则可能是活动名；
                # 用池内从者名反向匹配可覆盖这类命名差异（如 Lilim Harlot）。
                best_name = 0
                for sn in m.get("name_norms") or ():
                    if sn and sn in nn:
                        best_name = max(best_name, len(sn))
                if best_name:
                    score = 28.0 + best_name / 100.0
                else:
                    shared = _lcs_len(nn, mnn)
                    if shared < 4:
                        continue
                    score = 10.0 + shared
            cands.append((score, len(mnn), -abs((m["sd"] - day).days), m))
        if not cands:
            continue
        cands.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
        top = cands[0]
        tied = [c for c in cands if c[:3] == top[:3]]
        if len({tuple(c[3]["featured"]) for c in tied}) > 1:
            continue
        out[gid] = list(top[3]["featured"])
    return out


def load_gacha_dates() -> dict[int, dict]:
    """人工核对的卡池开闭时间覆盖（优先于 Atlas/Mooncell 原始时间）。"""
    path = os.path.join(OVERRIDES_DIR, "gacha_dates.json")
    data = _load_json(path)
    raw = data.get("items") if isinstance(data, dict) else {}
    out: dict[int, dict] = {}
    if not isinstance(raw, dict):
        return out
    for key, val in raw.items():
        if not isinstance(val, dict):
            continue
        try:
            gid = int(key)
        except (TypeError, ValueError):
            continue
        row = {}
        for field in ("opened_at", "closed_at"):
            if field in val:
                try:
                    row[field] = int(val.get(field) or 0)
                except (TypeError, ValueError):
                    pass
        if row:
            out[gid] = row
    return out


def gen_gacha_ids() -> dict | None:
    path = os.path.join(RAW_ATLAS, "nice_gacha.json")
    if not os.path.exists(path):
        return None
    available = load_gacha_available()
    manual_featured = load_gacha_featured()
    daily_featured = load_gacha_daily_schedules()
    date_overrides = load_gacha_dates()
    fallback = _mooncell_featured_fallback()
    items: dict[str, dict] = {}
    for g in _load_game_gacha_rows():
        try:
            gid = int(g.get("id") or 0)
        except (TypeError, ValueError):
            continue
        name = str(g.get("name") or "").strip()
        if not gid or not name:
            continue
        featured = [int(x) for x in (g.get("featuredSvtIds") or [])]
        if not featured and gid not in available:
            featured = fallback.get(gid, [])
        if gid in manual_featured:
            # 人工核对的单池 UP 名单（非每日替换池）优先于 Atlas/Mooncell。
            featured = list(manual_featured[gid])
        if gid in daily_featured:
            # 每日替换池用批量逐日时序，优先于活动级并集/旧人工补丁。
            featured = list(daily_featured[gid])
        item = {
            "name": name,
            "type": g.get("type") or "",
            "opened_at": int(g.get("openedAt") or 0),
            "closed_at": int(g.get("closedAt") or 0),
            "featured": featured,
        }
        try:
            item.update(date_overrides.get(gid) or {})
        except Exception:
            pass
        if gid in available:
            item["available"] = available[gid]
        items[str(gid)] = item
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": ["raw/atlas/nice_gacha.json",
                   "overrides/gacha_extra.json",
                   "raw/gacha/gacha_raw.json",
                   "overrides/gacha_available.json",
                   "overrides/gacha_featured.json",
                   "overrides/gacha_daily_schedules.json",
                   "overrides/gacha_dates.json"],
        "desc": "游戏 gachaId → 名称/类型/时间/UP 名单/特殊池可获得从者（CN；2016 年起缺失项由 Chaldea 旧 ID + Mooncell 旧池补）",
        "count": len(items),
        "counts": {"gachas": len(items),
                   "with_featured": sum(1 for v in items.values() if v["featured"]),
                   "with_available": sum(1 for v in items.values() if v.get("available")),
                   "with_daily_schedule": len(daily_featured)},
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
        elif name == "gacha_ids":
            for gid, item in list(items.items())[:5000]:
                if not isinstance(item, dict):
                    errs.append(f"{name}: {gid} 不是对象")
                    break
                av = item.get("available")
                if av is not None and (not isinstance(av, list) or not av):
                    errs.append(f"{name}: {gid} 的 available 必须是非空数组")
                    break
                if av is not None and any(not isinstance(x, int) or isinstance(x, bool)
                                          for x in av):
                    errs.append(f"{name}: {gid} 的 available 含非整数")
                    break
        elif not v:
            errs.append(f"{name}: {k} 值为空")
            break
    if name == "ascension":
        forms = payload.get("forms")
        if not isinstance(forms, dict) or not forms:
            errs.append(f"{name}: forms 为空或不是对象")
        else:
            for k, v in list(forms.items())[:2000]:
                fs = v.get("forms") if isinstance(v, dict) else None
                if not isinstance(fs, list) or not fs:
                    errs.append(f"{name}: forms.{k} 没有形态")
                    break
                for row in fs:
                    if not {"key", "kind", "label", "alignment", "attribute", "traits"} <= set(row):
                        errs.append(f"{name}: forms.{k} 形态行缺字段 {row}")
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
