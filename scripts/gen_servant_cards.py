#!/usr/bin/env python3
"""从者卡机器契约（单文件、CN/JP 两个投影）。

来源：raw CN/JP → generate.py 渲染旧版 MD（内存）→ card-render 解析器 → JSON。
不再依赖 entities/servants/{CN,JP} 目录。

产物：data/servant_cards.json
  {schema_version, count, items: {sid: {regions: {CN: model, JP: model}}}}
玛修 800100 手工维护，不自动生成。
"""
from __future__ import annotations

import copy
import datetime
import importlib.util
import json
import os
import re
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
                 os.path.expanduser("~/fgo/.deps")):
        if cand and Path(cand).is_dir() and cand not in sys.path:
            sys.path.insert(0, cand)

sys.path.insert(0, str(WIKI))
sys.path.insert(0, str(WIKI / "scripts"))
from jp_translation import (has_translation, load_cache, load_manual,  # noqa: E402
                            load_raw, translate_jp_md, translated_raw)


def _display_lookup(manual, cache) -> dict:
    out = {}
    for src in (cache.get("display") or {}, manual.get("display") or {}):
        if not isinstance(src, dict):
            continue
        for k, v in src.items():
            cn = v.get("cn") if isinstance(v, dict) else (v if isinstance(v, str) else "")
            if cn:
                out[str(k)] = str(cn)
    return out


def _fix_translated_model(tl, jp, display) -> None:
    """恢复 name_jp/羁绊礼装原文，并把追加/职阶技能标签换成中文。"""
    if not isinstance(tl, dict) or not isinstance(jp, dict):
        return
    _copy_name_jp(tl, jp)
    if "bond" in jp and "bond" in tl:
        # 羁绊礼装未纳入本次试译范围，保持原文，避免出现中文名 + 日文描述混排
        tl["bond"] = copy.deepcopy(jp.get("bond") or {})
    for key in ("append_skills", "class_skills"):
        rows = tl.get(key)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            lab = row.get("values_label")
            if isinstance(lab, str) and lab in display:
                row["values_label"] = display[lab]
            for fn in row.get("funcs") or []:
                if isinstance(fn, dict) and isinstance(fn.get("label"), str):
                    fn["label"] = display.get(fn["label"], fn["label"])
    # forms 内部已由 _copy_name_jp 递归；标签一般随主技能/宝具，无需重复


def _copy_name_jp(tl, jp) -> None:
    """把 CN_TL 模型里的 name_jp 还原为日服原文（试译只改主文本）。"""
    if not isinstance(tl, dict) or not isinstance(jp, dict):
        return
    if "np" in tl and isinstance(tl["np"], dict) and isinstance(jp.get("np"), dict):
        tl["np"]["name_jp"] = jp["np"].get("name_jp") or jp["np"].get("name", "")
        tl["np"].setdefault("name", tl["np"].get("name", ""))
    for key in ("skills", "append_skills", "class_skills"):
        tl_list = tl.get(key)
        jp_list = jp.get(key)
        if isinstance(tl_list, list) and isinstance(jp_list, list) and len(tl_list) == len(jp_list):
            for a, b in zip(tl_list, jp_list):
                if isinstance(a, dict) and isinstance(b, dict):
                    a["name_jp"] = b.get("name_jp") or b.get("name", "")
    if isinstance(tl.get("forms"), list) and isinstance(jp.get("forms"), list):
        for a, b in zip(tl["forms"], jp["forms"]):
            _copy_name_jp(a, b)


def _art_urls(data: dict) -> list[str]:
    """立绘池：四张再临 + 全部灵衣（与旧 FGOUID 侧读取 raw 的口径一致）。"""
    cg = ((data.get("extraAssets") or {}).get("charaGraph") or {})
    out: list[str] = []
    asc = cg.get("ascension") or {}
    for k in sorted(asc, key=lambda x: int(x) if str(x).isdigit() else 99):
        u = asc.get(k)
        if isinstance(u, str) and u:
            out.append(u)
    for u in (cg.get("costume") or {}).values():
        if isinstance(u, str) and u:
            out.append(u)
    return list(dict.fromkeys(out))


def _split_blocks(section: str, pattern: str) -> list[tuple[str, str]]:
    parts = re.split(pattern, section, flags=re.M)
    out = []
    for i in range(1, len(parts) - 1, 2):
        out.append((parts[i], parts[i + 1]))
    return out


def _parse_skill_modules(bd, text: str) -> list[list[dict]]:
    body = bd._section(text, "持有技能")
    blocks = _split_blocks(body, r"^###\s*技能模组\s*(\d+)\s*$")
    if not blocks:
        return []
    return [bd.parse_skills("## 持有技能\n" + block)
            for _no, block in sorted(blocks, key=lambda b: int(b[0]))]


def _parse_np_variants(bd, text: str, sid: str) -> tuple[list[dict], bool]:
    body = bd._section(text, "宝具")
    blocks = _split_blocks(body, r"^\*\*宝具模组\s*(\d+)\*\*\s*$")
    from_modules = bool(blocks)
    if not blocks:
        blocks = _split_blocks(body, r"^\*\*(未强化|强化前|强化后)\*\*\s*$")
    if not blocks:
        return [], False
    out = []
    for _no, block in blocks:
        try:
            np = bd._parse_np_block(block, sid)
        except Exception:
            continue
        if np and np.get("name") and np.get("name") != "？？？":
            np["module"] = len(out) + 1
            out.append(np)
    return out, from_modules


def _apply_special(bd, model: dict, md: str, ent: dict, sid: str) -> None:
    feats = ent.get("features") or {}
    npv, from_modules = _parse_np_variants(bd, md, sid)
    skm = _parse_skill_modules(bd, md)
    uniq, seen = [], set()
    if from_modules:
        for n in npv:
            sig = json.dumps({k: n.get(k) for k in ("name", "rank", "effects")},
                             ensure_ascii=False, sort_keys=True)
            if n.get("name") != "？？？" and sig not in seen:
                seen.add(sig)
                uniq.append(n)
    else:
        by_name: dict[str, dict] = {}
        for n in npv:
            if n.get("name") and n.get("name") != "？？？":
                by_name[str(n["name"])] = n
        uniq = list(by_name.values())
    want = feats.get("np_nums") or []
    if feats.get("np_modules") and want and len(uniq) > len(want):
        uniq = uniq[-len(want):] if from_modules else uniq[:len(want)]
    model["np_variants"] = uniq
    model["skill_modules"] = skm
    model["_special"] = {"features": feats, "status": ent.get("status"),
                         "note": ent.get("note")}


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
    special = {}
    try:
        reg = json.loads((WIKI / "data" / "special_servants.json").read_text(encoding="utf-8"))
        for ent in reg.get("servants", []):
            if ent.get("internalId"):
                special[str(ent["internalId"])] = ent
    except Exception:
        special = {}

    ids = set()
    for region in ("CN", "JP"):
        for p in (WIKI / "raw" / "servants" / region).glob("*.json"):
            ids.add(p.stem)
    items, stats, fails = {}, {"CN": 0, "JP": 0, "CN_TL": 0}, []
    manual_tl, cache_tl = load_manual(), load_cache()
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
                    model = bd.parse_servant(sid, region, md)
                    model["art_urls"] = _art_urls(data)
                    if sid in special:
                        _apply_special(bd, model, md, special[sid], sid)
                    regions[region] = model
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
        if "CN" not in regions and "JP" in regions:
            jp_raw = load_raw(sid, "JP")
            if jp_raw and has_translation(sid, jp_raw, manual=manual_tl, cache=cache_tl):
                try:
                    jp_md = gen.generate(jp_raw)
                    tl_md = translate_jp_md(jp_md, sid, jp_raw,
                                            manual=manual_tl, cache=cache_tl)
                    tl_raw, _hits = translated_raw(sid, jp_raw,
                                                   manual=manual_tl, cache=cache_tl)
                    tl_model = bd.parse_servant(sid, "JP", tl_md,
                                                raw_data=tl_raw, translated=True)
                    tl_model["art_urls"] = _art_urls(jp_raw)
                    if sid in special:
                        _apply_special(bd, tl_model, tl_md, special[sid], sid)
                    display = _display_lookup(manual_tl, cache_tl)
                    _fix_translated_model(tl_model, regions["JP"], display)
                    tl_model["translated"] = True
                    regions["CN_TL"] = tl_model
                    stats["CN_TL"] += 1
                except Exception as e:  # noqa: BLE001
                    fails.append(f"{sid}/CN_TL: {type(e).__name__}: {str(e).splitlines()[0][:100]}")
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
          f"（CN {stats['CN']} / JP {stats['JP']} / CN_TL {stats['CN_TL']}，失败 {len(fails)}）")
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
