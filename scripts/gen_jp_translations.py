#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 JP-only 从者中文试译缓存（data/jp_translation_cache.json）。

优先级：人工覆盖（overrides/） > 已有有效缓存 > 官方 CN/JP 记忆库 > AI 补全。
只读 raw；不修改 raw、MD 或 servant_cards.json；不覆盖人工覆盖文件。

用法：
  python3 scripts/gen_jp_translations.py --report            # 只看覆盖情况，不调用 AI
  python3 scripts/gen_jp_translations.py --report --no-ai
  python3 scripts/gen_jp_translations.py --apply             # TM + AI 补全并写缓存
  python3 scripts/gen_jp_translations.py --apply --no-ai     # 只写 TM 匹配结果
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path
from collections import Counter

from jp_translation import (
    CACHE_PATH, MANUAL_PATH, SCHEMA_VERSION, TM, WIKI,
    _field_pairs_for_raw, _json_dump, field_kind, jp_only_ids,
    load_cache, load_manual, load_raw, raw_path, sha, translate_jp_md,
    validate_display_line, validate_translation,
)

try:
    import fgo_api_types  # noqa: F401
except ImportError:
    for _cand in (os.environ.get("FGO_DEPS"), os.path.expanduser("~/fgo/.deps"),
                  os.path.expanduser("~/fgo/.deps")):
        if _cand and Path(_cand).is_dir() and _cand not in sys.path:
            sys.path.insert(0, _cand)

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "deepseek/deepseek-chat"
BATCH_SIZE = 12


def _has_kana(t: str) -> bool:
    return bool(re.search(r"[\u3040-\u30ff]", t or ""))


def _needs_translation(t: str) -> bool:
    """纯 ASCII/数字/符号无需翻译；有日文假名或汉字才处理。"""
    return bool(re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", t or ""))


def _load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _extract_json(text: str):
    if not text:
        return None
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    try:
        obj = json.loads(s)
        return obj if isinstance(obj, (dict, list)) else None
    except Exception:
        pass
    m = re.search(r"\{.*\}", s, re.S)
    if m:
        try:
            obj = json.loads(m.group(0))
            return obj if isinstance(obj, (dict, list)) else None
        except Exception:
            return None
    return None


def _rid(it: dict) -> str:
    return f"{it['sid']}::{it['key']}"


def _ai_call(items: list[dict], glossary: dict, model: str, note: str = "") -> dict:
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not key:
        raise RuntimeError("OPENROUTER_API_KEY 未设置")
    g = {k: v for k, v in glossary.items() if k and v}
    payload_items = [
        {"id": _rid(it), "kind": ("name" if it["kind"] == "name" else
                                  "display" if it["kind"] == "display" else "detail"),
         "text": it["jp"]}
        for it in items
    ]
    system = (
        "你是 Fate/Grand Order 简体中文资料编辑。请把用户给出的日文内容翻译成简体中文。\n"
        "硬性要求：\n"
        "1. 使用 FGO 简体中文官方术语（如 宝具值、暴击威力、力指令卡、技指令卡、迅指令卡、"
        "过量充能、职阶、付与、弱化、强化、无敌贯通、负面效果）。\n"
        "2. 每条独立翻译，不得合并、总结、补充或删除；保持句意完整。\n"
        "3. 必须原样保留数字、百分比、〔〕、< >、{{...}}、＆、＋、+、换行，以及分句数量与顺序。\n"
        "4. kind=name 时保留结尾的阶级/等级（如 EX、A、B+、-）；宝具名/人名使用通行的简体中文译名或音译。\n"
        "5. kind=display 时保留 Markdown/格式标记（**、###、|、[[ ]]、链接/图片语法）但翻译其中日文文字。\n"
        "6. 只输出一个 JSON 对象，key 必须与输入 id 完全一致，value 为简体中文译文。不要输出解释。\n"
        "参考术语表（日文→中文）：" + json.dumps(g, ensure_ascii=False)
        + (("\n" + note) if note else "")
    )
    user = json.dumps({"items": payload_items}, ensure_ascii=False)
    req_body = {
        "model": model,
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    req = urllib.request.Request(
        OPENROUTER_URL,
        data=json.dumps(req_body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "X-Title": "fgo-wiki-jp-translation",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as r:
        data = json.loads(r.read().decode("utf-8"))
    content = (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
    obj = _extract_json(content)
    if not isinstance(obj, dict):
        raise RuntimeError(f"AI 返回不是 JSON 对象：{content[:200]}")
    return obj


def _ai_round(pending: list[dict], glossary: dict, model: str,
              note: str = "", tag: str = "AI") -> tuple[dict, dict, list]:
    """一轮调用：返回 (通过校验的结果, 失败项->错误, 请求错误列表)。"""
    good, bad, errors = {}, {}, []
    for i in range(0, len(pending), BATCH_SIZE):
        batch = pending[i:i + BATCH_SIZE]
        got = {}
        for attempt in range(2):
            try:
                got = _ai_call(batch, glossary, model, note=note)
                break
            except Exception as e:  # noqa: BLE001
                err = f"batch {i // BATCH_SIZE + 1} attempt {attempt + 1}: {type(e).__name__}: {e}"
                errors.append(err)
                print("  !", err, file=sys.stderr)
                time.sleep(1 + attempt)
        for it in batch:
            rid = _rid(it)
            cn = got.get(rid)
            if not isinstance(cn, str) or not cn.strip():
                bad[rid] = ["missing AI result"]
                continue
            cn = cn.strip()
            if it["kind"] == "display":
                errs = validate_display_line(it["jp"], cn)
            else:
                errs = validate_translation(it["jp"], cn, is_name=it["kind"] == "name")
            if errs:
                bad[rid] = errs
                continue
            good[rid] = cn
        print(f"  {tag} 批 {i // BATCH_SIZE + 1}/{(len(pending) + BATCH_SIZE - 1) // BATCH_SIZE}"
              f"：{len([it for it in batch if _rid(it) in good])}/{len(batch)}")
    return good, bad, errors


def _ai_translate(pending: list[dict], model: str) -> dict:
    tm = TM()
    glossary = tm.glossary()
    out, errors = {}, []
    # 第一轮：标准提示
    good, bad, errs = _ai_round(pending, glossary, model)
    out.update(good)
    errors.extend(errs)
    # 第二轮：把校验失败原因回传给模型，要求重译（尤其是残留假名/数值不一致）
    for round_no in range(2):
        retry_items = [it for it in pending if _rid(it) in bad]
        if not retry_items:
            break
        note = ("上一次输出未通过校验，必须重新翻译：不要保留任何日文假名（包括片假名/平假名），"
                "所有数字/百分比/{{占位符}}/〔〕/< >/＆/＋/换行必须与原文逐项一致，"
                "不得合并或省略任何效果。\n")
        good, bad2, errs = _ai_round(retry_items, glossary, model, note=note, tag=f"AI重试{round_no + 1}")
        out.update(good)
        errors.extend(errs)
        bad = bad2
    for key, errs in bad.items():
        errors.append(f"invalid AI result {key}: {', '.join(errs)}")
    return out, errors


def _load_generate():
    import importlib.util
    spec = importlib.util.spec_from_file_location("fgo_generate", WIKI / "generate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    mod.WIKI = str(WIKI)
    return mod


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="写入 data/jp_translation_cache.json")
    ap.add_argument("--report", action="store_true", help="只输出报告（默认）")
    ap.add_argument("--no-ai", action="store_true", help="不调用 AI，只用人工/TM/已有缓存")
    ap.add_argument("--model", default=os.environ.get("JP_TRANSLATION_MODEL", DEFAULT_MODEL))
    ap.add_argument("--sid", action="append", help="只处理指定从者 ID，可重复")
    a = ap.parse_args()

    tm = TM()
    manual = load_manual()
    old_cache = load_cache()
    manual_fields = {str(sid): (item or {}).get("fields") or {}
                     for sid, item in (manual.get("servants") or {}).items()
                     if isinstance(item, dict)}
    old_entries = {str(sid): fields for sid, fields in (old_cache.get("entries") or {}).items()
                   if isinstance(fields, dict)}
    ids = jp_only_ids()
    if a.sid:
        want = {str(x) for x in a.sid}
        ids = [x for x in ids if x in want]

    new_entries: dict[str, dict] = {}
    pending = []
    manual_count = cache_count = tm_count = 0
    skipped_neutral = 0
    field_stats = Counter()
    missing_manual = []
    invalid_manual = []

    for sid in ids:
        jp_data = load_raw(sid, "JP")
        fields = _field_pairs_for_raw(jp_data)
        print(f"[{sid}] {jp_data.get('name') or ''}：{len(fields)} 个字段")
        entries = {}
        for key, jp in fields:
            if not _needs_translation(jp):
                skipped_neutral += 1
                continue
            kind = field_kind(key)
            # 1. manual
            ment = (manual_fields.get(sid) or {}).get(key)
            if isinstance(ment, dict) and ment.get("cn"):
                h = str(ment.get("jp_hash") or "")
                if h and h != sha(jp):
                    invalid_manual.append(f"{sid}/{key}: hash mismatch")
                elif h == sha(jp) or (not h and str(ment.get("jp") or "") == jp):
                    cn = str(ment["cn"]).strip()
                    bad = validate_translation(jp, cn, is_name=kind == "name")
                    if bad:
                        invalid_manual.append(f"{sid}/{key}: {', '.join(bad)}")
                    else:
                        entries[key] = {"jp": jp, "jp_hash": sha(jp), "cn": cn,
                                        "method": "human", "reviewed": True}
                        manual_count += 1
                        field_stats[kind] += 1
                        continue
            # 2. existing cache with matching hash
            cent = (old_entries.get(sid) or {}).get(key)
            if isinstance(cent, dict) and cent.get("cn") and str(cent.get("jp_hash") or "") == sha(jp):
                cn = str(cent["cn"]).strip()
                if not validate_translation(jp, cn, is_name=kind == "name"):
                    entries[key] = {"jp": jp, "jp_hash": sha(jp), "cn": cn,
                                    "method": str(cent.get("method") or "cache")}
                    cache_count += 1
                    field_stats[kind] += 1
                    continue
            # 3. TM
            cn = tm.translate(key, jp)
            if cn and not validate_translation(jp, cn, is_name=kind == "name"):
                entries[key] = {"jp": jp, "jp_hash": sha(jp), "cn": cn, "method": "tm"}
                tm_count += 1
                field_stats[kind] += 1
                continue
            # 4. AI pending
            pending.append({"sid": sid, "key": key, "jp": jp, "kind": kind})
        new_entries[sid] = entries

    if pending and not a.no_ai:
        print(f"\n需要 AI 翻译 {len(pending)} 个字段（model={a.model}）...")
        ai_out, ai_errors = _ai_translate(pending, a.model)
    else:
        ai_out, ai_errors = {}, []
    ai_count = 0
    for it in pending:
        cn = ai_out.get(_rid(it)) if ai_out else None
        if not cn:
            continue
        bad = validate_translation(it["jp"], cn, is_name=it["kind"] == "name")
        if bad:
            ai_errors.append(f"{it['sid']}/{it['key']}: {', '.join(bad)}")
            continue
        new_entries[it["sid"]][it["key"]] = {
            "jp": it["jp"], "jp_hash": sha(it["jp"]), "cn": cn, "method": "ai",
        }
        ai_count += 1
        field_stats[it["kind"]] += 1

    selected_ids = list(ids)
    # ---- 展示文本残余行（NP 重组句 / 技能弹窗标签 / 特殊说明）----
    old_display = {str(k): v for k, v in ((old_cache.get("display") or {}) if isinstance(old_cache, dict) else {}).items()}
    proxy_cache = {"entries": new_entries, "display": old_display}
    gen = None
    display_errors = []
    try:
        gen = _load_generate()
    except Exception as e:  # noqa: BLE001
        display_errors.append(f"load generate.py failed: {type(e).__name__}: {e}")
    display_pending = {}
    display_skipped = []
    if gen is not None:
        for sid in ids:
            jp_data = load_raw(sid, "JP")
            try:
                jp_md = gen.generate(jp_data)
            except Exception as e:  # noqa: BLE001
                display_skipped.append(f"{sid}: {type(e).__name__}")
                continue
            try:
                _, res = translate_jp_md(jp_md, sid, jp_data, manual=manual,
                                         cache=proxy_cache, return_residual=True)
            except Exception as e:  # noqa: BLE001
                display_errors.append(f"{sid} md translate: {type(e).__name__}: {e}")
                continue
            for line in res:
                display_pending.setdefault(line, []).append(sid)
        if display_pending and not a.no_ai:
            disp_items = [{"sid": "_display", "key": line, "kind": "display", "jp": line}
                          for line in display_pending]
            print(f"\n需要 AI 翻译展示文本残余 {len(disp_items)} 行...")
            ai_disp, disp_errs = _ai_translate(disp_items, a.model)
            display_errors.extend(disp_errs)
            for it in disp_items:
                cn = ai_disp.get(_rid(it))
                if not cn:
                    continue
                bad = validate_display_line(it["jp"], cn)
                if bad:
                    display_errors.append(f"display {it['jp'][:50]}: {', '.join(bad)}")
                    continue
                old_display[it["jp"]] = {"cn": cn, "method": "ai"}
            proxy_cache["display"] = old_display
            # 再跑一遍，统计是否仍有残余
            display_pending = {}
            for sid in ids:
                jp_data = load_raw(sid, "JP")
                try:
                    jp_md = gen.generate(jp_data)
                    _, res = translate_jp_md(jp_md, sid, jp_data, manual=manual,
                                             cache=proxy_cache, return_residual=True)
                except Exception:
                    continue
                for line in res:
                    display_pending.setdefault(line, []).append(sid)

    print("\n=== 翻译覆盖报告 ===")
    print(f"JP-only 从者：{len(ids)}；有效字段：{sum(field_stats.values())}；"
          f"人工 {manual_count} / 缓存 {cache_count} / 记忆库 {tm_count} / AI {ai_count}；"
          f"跳过中性文本 {skipped_neutral}")
    print(f"字段统计：{dict(field_stats)}")
    total_fields = sum(len(_field_pairs_for_raw(_load_json(
        __import__('jp_translation').raw_path(sid, 'JP'), {}))) for sid in ids)
    print(f"全部原始字段：{total_fields}；仍需 AI/人工：{len(pending) - ai_count}")
    if invalid_manual:
        print("人工覆盖失效/无效：")
        for x in invalid_manual[:20]:
            print("  -", x)
    if pending:
        miss = [x for x in pending if _rid(x) not in (ai_out or {})]
        if miss:
            print(f"未完成字段 {len(miss)}（示例）：")
            for it in miss[:30]:
                print(f"  - {it['sid']} {it['key']} {it['kind']} {it['jp'][:60]}")
    if ai_errors:
        print(f"AI 校验/请求错误 {len(ai_errors)}：")
        for e in ai_errors[:20]:
            print("  !", e)

    # ---- 追加/职阶技能的弹窗标签（卡片「数值来源」）----
    labels = {}
    for sid in ids:
        jp_data = load_raw(sid, "JP")
        for ap in jp_data.get("appendPassive") or []:
            for fn in (ap.get("skill") or {}).get("functions") or []:
                lab = str(fn.get("funcPopupText") or "").strip()
                if lab and _needs_translation(lab):
                    labels.setdefault(lab, []).append(sid)
        for cp in jp_data.get("classPassive") or []:
            for fn in cp.get("functions") or []:
                lab = str(fn.get("funcPopupText") or "").strip()
                if lab and _needs_translation(lab):
                    labels.setdefault(lab, []).append(sid)
    pending_labels = [x for x in labels if x not in old_display]
    if pending_labels and not a.no_ai:
        print(f"\n需要 AI 翻译技能标签 {len(pending_labels)} 个...")
        lab_items = [{"sid": "_label", "key": x, "kind": "display", "jp": x}
                     for x in pending_labels]
        ai_lab, lab_errs = _ai_translate(lab_items, a.model)
        display_errors.extend(lab_errs)
        for it in lab_items:
            cn = ai_lab.get(_rid(it))
            if not cn:
                continue
            bad = validate_display_line(it["jp"], cn)
            if bad:
                display_errors.append(f"label {it['jp']}: {', '.join(bad)}")
                continue
            old_display[it["jp"]] = {"cn": cn, "method": "ai"}
    pending_labels = [x for x in labels if x not in old_display]
    print(f"展示文本残余：{'已清空' if not display_pending else str(len(display_pending)) + ' 行'}"
          + (f"；技能标签残余 {len(pending_labels)}" if pending_labels else '')
          + (f"；跳过 {len(display_skipped)} 位 raw 校验失败" if display_skipped else ""))
    if display_errors:
        print(f"展示文本错误 {len(display_errors)}：")
        for e in display_errors[:20]:
            print("  !", e)

    if a.apply:
        cache_entries = {}
        selected = set(selected_ids)
        # --sid 或国服实装后的旧条目：不丢数据，保留原缓存（标记 superseded，供清理脚本处理）
        for sid, fields in sorted(old_entries.items()):
            if sid in selected:
                continue
            kept = {}
            superseded = raw_path(sid, "CN").exists()
            for k, v in (fields or {}).items():
                if not isinstance(v, dict):
                    continue
                nv = dict(v)
                if superseded:
                    nv["superseded"] = True
                kept[k] = nv
            if kept:
                cache_entries[sid] = kept
        for sid, fields in sorted(new_entries.items()):
            clean = {k: v for k, v in fields.items()
                     if str(v.get("method") or "") != "human"}
            if clean:
                cache_entries[sid] = clean
        new_parts = {"entries": cache_entries}
        if old_display:
            new_parts["display"] = dict(sorted(old_display.items()))
        old_cmp = {"entries": old_cache.get("entries") or {}}
        if old_cache.get("display"):
            old_cmp["display"] = old_cache.get("display")
        if old_cmp == new_parts:
            print("\n缓存无变化（未重写 generated_at）")
        else:
            payload = {
                "schema_version": SCHEMA_VERSION,
                "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                **new_parts,
            }
            _json_dump(CACHE_PATH, payload)
            print(f"\n已写缓存：{CACHE_PATH}")
    else:
        print("\n（未加 --apply，未写缓存）")
    return 0 if not pending or ai_out or a.no_ai else 1


if __name__ == "__main__":
    raise SystemExit(main())
