#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成素材掉落契约 ``data/material_drops.json``。

数据范围（2026-12-19 决策）：
  * 掉落样本：Atlas Academy API /nice/JP/quest/{quest_id}/{phase}（日服常驻自由本）
  * 副本范围：``type=free``；每个 quest 只取最新 phase（与关卡配置卡默认一致）
  * 道具名：Atlas ``export/CN/nice_item.json`` 优先，CN 没有该道具才回退 JP 名
  * 契约只保存原始样本与名称，AP/个与 Top N 由 FGOUID 计算

用法：
  python3 scripts/gen_material_drops.py            # 使用 20 小时 raw 缓存
  python3 scripts/gen_material_drops.py --force    # 强制重抓
  python3 scripts/gen_material_drops.py --check    # 只校验现有契约（不联网）
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path

WIKI = Path(os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki")))
DATA_DIR = WIKI / "data"
RAW_DIR = WIKI / "raw" / "atlas"
PHASE_DIR = RAW_DIR / "material_drops_phase_JP"
META_PATH = DATA_DIR / "artifacts_meta.json"
SCHEMA_VERSION = 1
MAX_AGE = 20 * 3600
UA = {"User-Agent": "fgo-wiki/1.0"}

URL_ITEMS_CN = "https://api.atlasacademy.io/export/CN/nice_item.json"
URL_ITEMS_JP = "https://api.atlasacademy.io/export/JP/nice_item.json"
URL_FREE_JP = "https://api.atlasacademy.io/basic/JP/quest/phase/search?type=free"
URL_QUEST_JP = "https://api.atlasacademy.io/nice/JP/quest/{qid}/{phase}"


def _now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _sha256(payload: dict) -> str:
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:16]


def _load(path: Path):
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def _get_json(url: str, timeout: int = 60, tries: int = 4):
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                blob = r.read()
            return json.loads(blob)
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 404:
                raise
        except Exception as e:  # noqa: BLE001
            last = e
        if attempt + 1 < tries:
            time.sleep(min(4, 0.5 * (2 ** attempt)))
    raise RuntimeError(f"请求失败 {url}: {last}")


def _cached_json(path: Path, url: str, force: bool = False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not force and path.is_file():
        age = time.time() - path.stat().st_mtime
        if age < MAX_AGE:
            return _load(path)
    data = _get_json(url)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
    return data


def select_latest_free_phases(basic_rows: list[dict]) -> list[tuple[int, int]]:
    """同一 free quest 只保留最新 phase，返回 [(quest_id, phase)] 升序。"""
    by_id: dict[int, set[int]] = defaultdict(set)
    for row in basic_rows or []:
        if not isinstance(row, dict):
            continue
        if str(row.get("type") or "") != "free":
            continue
        try:
            qid = int(row.get("id") or 0)
            phase = int(row.get("phase") or 0)
        except (TypeError, ValueError):
            continue
        if qid > 0 and phase > 0:
            by_id[qid].add(phase)
    return sorted((qid, max(phases)) for qid, phases in by_id.items() if phases)


def _preferred_item(cn: dict | None, jp: dict | None) -> dict | None:
    """道具展示名：CN 已有则 CNC；CN 没有才回退 JP。"""
    src = cn if (cn and cn.get("name")) else jp
    if not src:
        return None
    jp_src = jp or cn or {}
    name = str(src.get("name") or "").strip()
    if not name:
        return None
    region = "CN" if src is cn else "JP"
    return {
        "name": name,
        "name_jp": str(jp_src.get("name") or name),
        "name_region": region,
        "type": str(src.get("type") or jp_src.get("type") or ""),
        "icon": str(src.get("icon") or jp_src.get("icon") or ""),
    }


def _build_items(items_cn, items_jp) -> dict[str, dict]:
    cn_by_id = {int(x["id"]): x for x in (items_cn or []) if isinstance(x, dict) and x.get("id")}
    jp_by_id = {int(x["id"]): x for x in (items_jp or []) if isinstance(x, dict) and x.get("id")}
    items: dict[str, dict] = {}
    for iid in sorted(set(cn_by_id) | set(jp_by_id)):
        row = _preferred_item(cn_by_id.get(iid), jp_by_id.get(iid))
        if row:
            items[str(iid)] = row
    return items


def build_payload(items_cn, items_jp, phase_items) -> dict:
    """纯函数：由道具导出与 (quest_id, phase, nice_phase) 组合成契约。"""
    items = _build_items(items_cn, items_jp)
    quests: list[dict] = []
    for qid, phase, ph in sorted(phase_items or [], key=lambda x: (int(x[0]), int(x[1]))):
        if not isinstance(ph, dict):
            continue
        if str(ph.get("type") or "") != "free":
            continue
        drops = []
        for d in ph.get("drops") or []:
            if not isinstance(d, dict) or d.get("type") != "item":
                continue
            try:
                iid = int(d.get("objectId") or 0)
                num = int(d.get("num") or 0)
                runs = int(d.get("runs") or 0)
                drop_count = int(d.get("dropCount") or 0)
                expected = float(d.get("dropExpected") or 0)
                variance = float(d.get("dropVariance") or 0)
            except (TypeError, ValueError):
                continue
            if iid <= 0 or num <= 0 or runs <= 0 or expected <= 0:
                continue
            drops.append({
                "item_id": iid,
                "num": num,
                "runs": runs,
                "drop_count": drop_count,
                "drop_expected": expected,
                "drop_variance": variance,
            })
        if not drops:
            continue
        drops.sort(key=lambda x: x["item_id"])
        quests.append({
            "quest_id": int(qid),
            "phase": int(phase),
            "name_jp": str(ph.get("name") or ""),
            "war_jp": str(ph.get("warLongName") or ""),
            "spot_jp": str(ph.get("spotName") or ""),
            "type": "free",
            "flags": list(ph.get("flags") or []),
            "consume": int(ph.get("consume") or 0),
            "consume_type": str(ph.get("consumeType") or ""),
            "runs": max([x["runs"] for x in drops] or [0]),
            "drops": drops,
        })
    counts = {
        "items": len(items),
        "quests": len(quests),
        "drops": sum(len(q["drops"]) for q in quests),
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": {
            "drops": URL_QUEST_JP,
            "names": "https://api.atlasacademy.io/export/{CN,JP}/nice_item.json",
            "drop_region": "JP",
            "name_region": "CN优先/JP兜底",
        },
        "counts": counts,
        "items": items,
        "quests": quests,
    }


def validate_payload(payload: dict, strict: bool = True) -> list[str]:
    errs: list[str] = []
    if not isinstance(payload, dict):
        return ["payload 不是对象"]
    if payload.get("schema_version") != SCHEMA_VERSION:
        errs.append(f"schema_version={payload.get('schema_version')} != {SCHEMA_VERSION}")
    items = payload.get("items") or {}
    quests = payload.get("quests") or []
    if not isinstance(items, dict) or not items:
        errs.append("items 为空")
    if not isinstance(quests, list) or not quests:
        errs.append("quests 为空")
    seen_quests: set[int] = set()
    total_drops = 0
    for q in quests:
        if not isinstance(q, dict):
            errs.append("quests 含非对象")
            continue
        qid = int(q.get("quest_id") or 0)
        if qid <= 0:
            errs.append("quest_id 非法")
        if qid in seen_quests:
            errs.append(f"重复 quest_id：{qid}")
        seen_quests.add(qid)
        if q.get("type") != "free":
            errs.append(f"quest {qid} 非 free")
        if not str(q.get("consume_type") or "") == "ap":
            errs.append(f"quest {qid} consume_type 非 ap")
        if int(q.get("consume") or 0) <= 0:
            errs.append(f"quest {qid} consume 非法")
        drops = q.get("drops") or []
        total_drops += len(drops)
        for d in drops:
            if not isinstance(d, dict):
                errs.append(f"quest {qid} drops 含非对象")
                continue
            iid = int(d.get("item_id") or 0)
            if str(iid) not in items:
                errs.append(f"quest {qid} 掉落道具 {iid} 不在 items")
            try:
                num = int(d.get("num") or 0)
                runs = int(d.get("runs") or 0)
                dc = int(d.get("drop_count") or 0)
                de = float(d.get("drop_expected") or 0)
                if num <= 0 or runs <= 0 or de <= 0:
                    errs.append(f"quest {qid} 掉落字段非法：{iid}")
                if abs(de - dc / runs) > 0.02:
                    errs.append(f"quest {qid} drop_expected 与 drop_count/runs 偏差过大：{iid}")
            except (TypeError, ValueError, ZeroDivisionError):
                errs.append(f"quest {qid} 掉落字段非数值：{iid}")
    counts = payload.get("counts") or {}
    if counts.get("items") != len(items):
        errs.append("counts.items 不一致")
    if counts.get("quests") != len(quests):
        errs.append("counts.quests 不一致")
    if counts.get("drops") != total_drops:
        errs.append("counts.drops 不一致")
    if strict and not errs:
        # 注：CN 名称优先由构建规则保证；这里只检查关键契约不变量。
        pass
    return errs


def _fetch_phases(pairs: list[tuple[int, int]], force: bool) -> list[tuple[int, int, dict]]:
    PHASE_DIR.mkdir(parents=True, exist_ok=True)

    def one(pair):
        qid, phase = pair
        path = PHASE_DIR / f"{qid}_{phase}.json"
        return qid, phase, _cached_json(path, URL_QUEST_JP.format(qid=qid, phase=phase), force)

    out = []
    workers = max(1, min(8, int(os.environ.get("MATERIAL_DROPS_WORKERS", "6"))))
    errors = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(one, p) for p in pairs]
        for fut in concurrent.futures.as_completed(futs):
            try:
                out.append(fut.result())
            except Exception as e:  # noqa: BLE001
                errors.append(e)
    if errors:
        # 任何必需 phase 抓取失败都中止，避免生成缺关卡的半截契约
        raise RuntimeError(f"{len(errors)} 个 quest phase 抓取失败；首个：{errors[0]}")
    out.sort(key=lambda x: (x[0], x[1]))
    return out


def _write_meta(payload: dict) -> None:
    try:
        meta = _load(META_PATH)
    except Exception:
        meta = {"schema_version": 1, "artifacts": {}}
    meta.setdefault("artifacts", {})["material_drops.json"] = {
        "count": payload.get("counts", {}).get("quests"),
        "counts": payload.get("counts") or {},
        "generated_at": payload.get("generated_at"),
        "sha256": _sha256(payload),
    }
    tmp = META_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(META_PATH)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="忽略 raw 缓存强制重抓")
    ap.add_argument("--check", action="store_true", help="只校验现有契约，不联网/不写文件")
    a = ap.parse_args(argv)
    out_path = DATA_DIR / "material_drops.json"
    if a.check:
        if not out_path.is_file():
            print(f"✗ 找不到 {out_path}")
            return 1
        payload = _load(out_path)
        errs = validate_payload(payload)
        print(f"{'✓' if not errs else '✗'} material_drops.json: {payload.get('counts')}")
        for e in errs:
            print("  !", e)
        return 1 if errs else 0

    old = None
    if out_path.is_file():
        try:
            old = _load(out_path)
        except Exception:
            old = None

    items_cn = _cached_json(RAW_DIR / "material_drops_items_CN.json", URL_ITEMS_CN, a.force)
    items_jp = _cached_json(RAW_DIR / "material_drops_items_JP.json", URL_ITEMS_JP, a.force)
    basic = _cached_json(RAW_DIR / "material_drops_free_phases_JP.json", URL_FREE_JP, a.force)
    pairs = select_latest_free_phases(basic)
    print(f"JP 自由本 quest {len(pairs)} 个；抓取最新 phase 掉落…")
    t0 = time.time()
    phase_items = _fetch_phases(pairs, a.force)
    print(f"phase 抓取完成：{len(phase_items)} 个（{time.time() - t0:.1f}s）")
    payload = build_payload(items_cn, items_jp, phase_items)
    errs = validate_payload(payload)
    if errs:
        print("✗ 契约校验失败：")
        for e in errs[:20]:
            print("  !", e)
        return 1
    # 条数骤降保护：保留旧产物，等人工/下次重跑
    if old and old.get("counts"):
        old_counts = old.get("counts") or {}
        for key in ("quests", "drops"):
            old_n = int(old_counts.get(key) or 0)
            new_n = int(payload["counts"].get(key) or 0)
            if old_n and new_n < old_n * 0.9 and not a.force:
                print(f"✗ {key} 条数骤降：{old_n} → {new_n}（保留旧产物；确认后用 --force）")
                return 1
    tmp = out_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(out_path)
    _write_meta(payload)
    print(f"✓ material_drops: {payload['counts']}")
    print(f"  → {out_path.relative_to(WIKI)} ({out_path.stat().st_size / 1024:.1f}KB)")
    print("  → data/artifacts_meta.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
