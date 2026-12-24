#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成素材掉落契约 ``data/material_drops.json``。

数据范围（2026-12-19 扩展决策）：
  * 掉落样本：Atlas Academy API /nice/JP/quest/{quest_id}/{phase}（日服）
  * 副本范围：
      - free：普通常驻自由本（basic free 列表，每个 quest 最新 phase）
      - white_paper：白纸化地球常驻自由本（nice war 401 的 spots，afterClear=repeatLast 且永久 open）
      - crown：常驻冠位戴冠战（各冠位戴冠戦 war 中「冠位研鑽戦」repeatLast 永久版本）
      - event：日服最近一年（含当前/未来）限时活动本（basic_event 中 end >= now-365d 且非永久哨兵；war 内 event repeatLast 的 AP 任务）
  * 敌人简略：从 nice phase.stages[].enemies[] 提取 wave → {name, hp}
  * 道具名：Atlas ``export/CN/nice_item.json`` 优先，CN 没有该道具才回退 JP 名
  * farmable：只对出现在收录副本 drops 中的道具置 true（圣晶石/圣杯/传承结晶等为 false）
  * 契约只保存原始样本/名称/敌人配置，AP/个、Top N 与“其他掉落”由 FGOUID 计算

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
URL_BASIC_WAR_JP = "https://api.atlasacademy.io/export/JP/basic_war.json"
URL_WAR_JP = "https://api.atlasacademy.io/nice/JP/war/{wid}"
URL_WAR_CN = "https://api.atlasacademy.io/export/CN/nice_war.json"
URL_BASIC_EVENT_JP = "https://api.atlasacademy.io/export/JP/basic_event.json"
WHITE_PAPER_WAR_ID = 401
EVENT_LOOKBACK_SECONDS = 365 * 86400
# Atlas 对永久开放 quest 的 closedAt 使用 2029-12-31 哨兵（1893423600）；留出安全阈值。
PERMANENT_CLOSED_AT = 1890000000
CATEGORIES = ("free", "white_paper", "crown", "event")
CATEGORY_TYPES = {"free": "free", "white_paper": "free", "crown": "event", "event": "event"}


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


def _iter_war_quests(war: dict):
    if not isinstance(war, dict):
        return
    for q in war.get("quests") or []:
        if isinstance(q, dict):
            yield q
    for spot in war.get("spots") or []:
        if not isinstance(spot, dict):
            continue
        for q in spot.get("quests") or []:
            if isinstance(q, dict):
                yield q


def _quest_latest_phase(q: dict) -> int:
    phases = []
    for p in q.get("phases") or []:
        try:
            v = int(p)
        except (TypeError, ValueError):
            continue
        if v > 0:
            phases.append(v)
    return max(phases) if phases else 1


def _is_permanent_quest(q: dict) -> bool:
    """常驻/永久哨兵 closedAt；限时活动 quest 的 closedAt 会早于哨兵。"""
    try:
        return int(q.get("closedAt") or 0) >= PERMANENT_CLOSED_AT
    except (TypeError, ValueError):
        return False


def select_white_paper_phases(nice_war: dict) -> list[tuple[int, int]]:
    """白纸化地球（war 401）中可重复刷取的常驻 free quest。"""
    out: set[tuple[int, int]] = set()
    for q in _iter_war_quests(nice_war):
        if str(q.get("type") or "") != "free":
            continue
        if str(q.get("afterClear") or "") != "repeatLast":
            continue  # 一次性高难关 / 奥尔加玛丽主线关卡
        flags = set(q.get("flags") or [])
        if flags & {"notRetrievable", "forceToNoDrop"}:
            continue
        if not _is_permanent_quest(q):
            continue
        try:
            qid = int(q.get("id") or 0)
        except (TypeError, ValueError):
            continue
        if qid > 0:
            out.add((qid, _quest_latest_phase(q)))
    return sorted(out)


def select_crown_phases(nice_war: dict) -> list[tuple[int, int]]:
    """冠位戴冠戦中常驻可刷的「冠位研鑽戦」quest（排除限时批次/一次性解放·認定战）。"""
    out: set[tuple[int, int]] = set()
    for q in _iter_war_quests(nice_war):
        if str(q.get("type") or "") != "event":
            continue
        if "冠位研鑽戦" not in str(q.get("name") or ""):
            continue
        if str(q.get("afterClear") or "") != "repeatLast":
            continue
        if not _is_permanent_quest(q):
            continue
        try:
            qid = int(q.get("id") or 0)
        except (TypeError, ValueError):
            continue
        if qid > 0:
            out.add((qid, _quest_latest_phase(q)))
    return sorted(out)


def select_event_war_infos(basic_events, now: int) -> dict[int, dict]:
    """最近一年（含当前/未来）日服限时活动 war → {war_id: {event_id,event_name,started_at,ended_at}}。

    条件：basic_event type=eventQuest、warIds 非空、endedAt 早于永久哨兵、endedAt >= now - 365 天。
    源数据中的更早活动/永久主线/幕间/冠位名代战等不归入 event。
    """
    out: dict[int, dict] = {}
    cutoff = now - EVENT_LOOKBACK_SECONDS
    for e in basic_events or []:
        if not isinstance(e, dict) or str(e.get("type") or "") != "eventQuest":
            continue
        war_ids = e.get("warIds") or []
        if not war_ids:
            continue
        try:
            start = int(e.get("startedAt") or 0)
            end = int(e.get("endedAt") or 0)
        except (TypeError, ValueError):
            continue
        if start <= 0 or end <= 0:
            continue
        if end >= PERMANENT_CLOSED_AT:
            continue
        if end < cutoff:
            continue
        try:
            event_id = int(e.get("id") or 0)
        except (TypeError, ValueError):
            event_id = 0
        info = {
            "event_id": event_id,
            "event_name": str(e.get("name") or ""),
            "started_at": start,
            "ended_at": end,
        }
        for wid in war_ids:
            try:
                v = int(wid)
            except (TypeError, ValueError):
                continue
            if v > 0 and (v not in out or start > out[v]["started_at"]):
                out[v] = info
    return out


def select_event_phases(nice_war: dict, now: int | None = None) -> list[tuple[int, int]]:
    """活动 war 中的可重复 AP 活动任务（排除剧情/一次性/道具消耗任务；不按 closedAt 排除已结束活动）。"""
    out: set[tuple[int, int]] = set()
    for q in _iter_war_quests(nice_war):
        if str(q.get("type") or "") != "event":
            continue
        if str(q.get("afterClear") or "") != "repeatLast":
            continue
        if str(q.get("consumeType") or "") not in ("ap", "apAndItem"):
            continue
        flags = set(q.get("flags") or [])
        if flags & {"notRetrievable", "forceToNoDrop"}:
            continue
        try:
            qid = int(q.get("id") or 0)
        except (TypeError, ValueError):
            continue
        if qid > 0:
            out.add((qid, _quest_latest_phase(q)))
    return sorted(out)


def build_cn_spot_map(cn_wars: list[dict]) -> dict[int, str]:
    """从 CN nice_war spots 建 quest_id → 中文地图地点映射。

    普通 free / 白纸化按 spot 下 quest 直接映射；冠位戴冠战 war 的 quest 在 CN war
    中挂在空 spot 下，但该 war 只有一个非空 spot（如「迦勒底之门」），用该唯一 spot 补齐。
    """
    out: dict[int, str] = {}
    for war in cn_wars or []:
        if not isinstance(war, dict):
            continue
        label = str(war.get("longName") or "") + str(war.get("name") or "")
        spots = [s for s in (war.get("spots") or []) if isinstance(s, dict)]
        nonempty = []
        for sname in (str(s.get("name") or "").strip() for s in spots):
            if sname and sname not in nonempty:
                nonempty.append(sname)
        sole = nonempty[0] if len(nonempty) == 1 and "冠位戴冠" in label else ""
        for spot in spots:
            sname = str(spot.get("name") or "").strip()
            for q in spot.get("quests") or []:
                if not isinstance(q, dict):
                    continue
                try:
                    qid = int(q.get("id") or 0)
                except (TypeError, ValueError):
                    continue
                spot_name = sname or sole
                if qid > 0 and spot_name:
                    out[qid] = spot_name
        for q in war.get("quests") or []:
            if not isinstance(q, dict) or not sole:
                continue
            try:
                qid = int(q.get("id") or 0)
            except (TypeError, ValueError):
                continue
            if qid > 0:
                out.setdefault(qid, sole)
    return out


def _extract_enemies(ph: dict) -> list[list[dict]]:
    """从 nice phase.stages[].enemies[] 提取 wave 级简略敌人（name/hp）。"""
    waves: list[list[dict]] = []
    for stage in ph.get("stages") or []:
        if not isinstance(stage, dict):
            continue
        wave: list[dict] = []
        for e in stage.get("enemies") or []:
            if not isinstance(e, dict):
                continue
            svt = e.get("svt") or {}
            name = str(svt.get("name") or e.get("name") or "")
            try:
                hp = int(e.get("hp") or 0)
            except (TypeError, ValueError):
                hp = 0
            if name or hp:
                wave.append({"name": name, "hp": hp})
        if wave:
            waves.append(wave)
    return waves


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
    def _int(key: str) -> int:
        try:
            return int(src.get(key) or jp_src.get(key) or 0)
        except (TypeError, ValueError):
            return 0

    return {
        "name": name,
        "name_jp": str(jp_src.get("name") or name),
        "name_region": region,
        "type": str(src.get("type") or jp_src.get("type") or ""),
        "icon": str(src.get("icon") or jp_src.get("icon") or ""),
        "background": str(src.get("background") or jp_src.get("background") or ""),
        "drop_priority": _int("dropPriority"),
        "priority": _int("priority"),
        # 官方道具开启/到期时间（Atlas startedAt/endedAt）：供消费端过滤已过期限时道具
        "started_at": _int("startedAt"),
        "ended_at": _int("endedAt"),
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


def build_payload(items_cn, items_jp, phase_items, cn_spot_map: dict[int, str] | None = None,
                  event_info_by_quest: dict[int, dict] | None = None) -> dict:
    """纯函数：由道具导出与 (category, quest_id, phase, nice_phase) 组合成契约。

    phase_items 也兼容旧的 3 元组 (quest_id, phase, nice_phase)（按 free 处理）。
    """
    items = _build_items(items_cn, items_jp)
    norm = []
    for row in phase_items or []:
        if not isinstance(row, (tuple, list)):
            continue
        if len(row) == 4:
            cat, qid, phase, ph = row
        elif len(row) == 3:
            cat, (qid, phase, ph) = "free", row
        else:
            continue
        if cat not in CATEGORIES:
            raise ValueError(f"未知副本类别：{cat}")
        norm.append((str(cat), int(qid), int(phase), ph))
    norm.sort(key=lambda x: (x[1], x[2]))
    quests: list[dict] = []
    for cat, qid, phase, ph in norm:
        if not isinstance(ph, dict):
            continue
        if str(ph.get("type") or "") != CATEGORY_TYPES[cat]:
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
        consume_items = []
        for c in ph.get("consumeItem") or []:
            if not isinstance(c, dict):
                continue
            it = c.get("item") or {}
            try:
                ciid = int(it.get("id") or 0)
                amount = int(c.get("amount") or 0)
            except (TypeError, ValueError):
                continue
            if ciid > 0 and amount > 0:
                consume_items.append({"item_id": ciid, "amount": amount})
        quests.append({
            "quest_id": qid,
            "phase": phase,
            "category": cat,
            "name_jp": str(ph.get("name") or ""),
            "war_jp": str(ph.get("warLongName") or ""),
            "spot_jp": str(ph.get("spotName") or ""),
            "spot_cn": str((cn_spot_map or {}).get(qid, "")),
            "event_name_jp": str((event_info_by_quest or {}).get(qid, {}).get("event_name") or "")
            if cat == "event" else "",
            "event_start_at": int((event_info_by_quest or {}).get(qid, {}).get("started_at") or 0)
            if cat == "event" else 0,
            "event_end_at": int((event_info_by_quest or {}).get(qid, {}).get("ended_at") or 0)
            if cat == "event" else 0,
            "recommend_lv": str(ph.get("recommendLv") or ""),
            "type": str(ph.get("type") or CATEGORY_TYPES[cat]),
            "flags": list(ph.get("flags") or []),
            "consume": int(ph.get("consume") or 0),
            "consume_type": str(ph.get("consumeType") or ""),
            "consume_items": consume_items,
            "runs": max([x["runs"] for x in drops] or [0]),
            "enemies": _extract_enemies(ph),
            "drops": drops,
        })
    drop_ids = {d["item_id"] for q in quests for d in q["drops"]}
    for key, row in items.items():
        try:
            row["farmable"] = int(key) in drop_ids
        except (TypeError, ValueError):
            row["farmable"] = False
    cat_counts = {c: sum(1 for q in quests if q["category"] == c) for c in CATEGORIES}
    counts = {
        "items": len(items),
        "quests": len(quests),
        "drops": sum(len(q["drops"]) for q in quests),
        "categories": cat_counts,
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": {
            "drops": URL_QUEST_JP,
            "names": "https://api.atlasacademy.io/export/{CN,JP}/nice_item.json",
            "drop_region": "JP",
            "name_region": "CN优先/JP兜底",
            "categories": "free（普通常驻自由本）/ white_paper（白纸化地球常驻自由本）/ crown（常驻冠位戴冠战·冠位研鑽戦）/ event（当前与未来日服限时活动本）",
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
    drop_ids: set[int] = set()
    cat_counts = {c: 0 for c in CATEGORIES}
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
        cat = str(q.get("category") or "")
        if cat not in CATEGORIES:
            errs.append(f"quest {qid} category 非法：{cat}")
        else:
            cat_counts[cat] += 1
            if str(q.get("type") or "") != CATEGORY_TYPES[cat]:
                errs.append(f"quest {qid} type 与 category 不匹配：{q.get('type')}/{cat}")
        ctype = str(q.get("consume_type") or "")
        if ctype not in ("ap", "apAndItem"):
            errs.append(f"quest {qid} consume_type 非法：{ctype}")
        if not isinstance(q.get("spot_cn"), str):
            errs.append(f"quest {qid} spot_cn 不是字符串")
        if not isinstance(q.get("event_name_jp"), str):
            errs.append(f"quest {qid} event_name_jp 不是字符串")
        if not isinstance(q.get("recommend_lv"), str):
            errs.append(f"quest {qid} recommend_lv 不是字符串")
        for ek in ("event_start_at", "event_end_at"):
            if not isinstance(q.get(ek), int) or int(q.get(ek) or 0) < 0:
                errs.append(f"quest {qid} {ek} 非法")
        if int(q.get("consume") or 0) <= 0:
            errs.append(f"quest {qid} consume 非法")
        citems = q.get("consume_items")
        if not isinstance(citems, list):
            errs.append(f"quest {qid} consume_items 不是列表")
        elif ctype == "apAndItem":
            if not citems:
                errs.append(f"quest {qid} apAndItem 缺少 consume_items")
            for ci in citems:
                if not isinstance(ci, dict) or int(ci.get("item_id") or 0) <= 0 or int(ci.get("amount") or 0) <= 0:
                    errs.append(f"quest {qid} consume_items 条目非法")
        enemies = q.get("enemies")
        if not isinstance(enemies, list):
            errs.append(f"quest {qid} enemies 不是列表")
        else:
            for wave in enemies:
                if not isinstance(wave, list):
                    errs.append(f"quest {qid} enemies 存在非 wave 列表")
                    continue
                for e in wave:
                    if not isinstance(e, dict) or "name" not in e or "hp" not in e:
                        errs.append(f"quest {qid} enemies 条目格式错误")
        drops = q.get("drops") or []
        total_drops += len(drops)
        for d in drops:
            if not isinstance(d, dict):
                errs.append(f"quest {qid} drops 含非对象")
                continue
            iid = int(d.get("item_id") or 0)
            drop_ids.add(iid)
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
    for key, row in items.items():
        if not isinstance(row, dict):
            errs.append(f"道具 {key} 非对象")
            continue
        if "farmable" not in row or not isinstance(row.get("farmable"), bool):
            errs.append(f"道具 {key} 缺少 bool farmable")
        else:
            try:
                if row["farmable"] != (int(key) in drop_ids):
                    errs.append(f"道具 {key} farmable 与掉落不一致")
            except (TypeError, ValueError):
                errs.append(f"道具 key 非整数：{key}")
    counts = payload.get("counts") or {}
    if counts.get("items") != len(items):
        errs.append("counts.items 不一致")
    for key, row in items.items():
        if not isinstance(row, dict):
            continue
        if not isinstance(row.get("background"), str):
            errs.append(f"item {key} background 不是字符串")
        for ik in ("drop_priority", "priority"):
            if not isinstance(row.get(ik), int):
                errs.append(f"item {key} {ik} 非法")
        for ik in ("started_at", "ended_at"):
            if not isinstance(row.get(ik), int) or int(row.get(ik) or 0) < 0:
                errs.append(f"item {key} {ik} 非法")
    if counts.get("quests") != len(quests):
        errs.append("counts.quests 不一致")
    if counts.get("drops") != total_drops:
        errs.append("counts.drops 不一致")
    if counts.get("categories") != cat_counts:
        errs.append(f"counts.categories 不一致：{counts.get('categories')} != {cat_counts}")
    if strict and not errs:
        # 注：CN 名称优先由构建规则保证；这里只检查关键契约不变量。
        pass
    return errs


def _discover_special_quests(force: bool, now: int | None = None) -> tuple[
        list[tuple[str, int, int]], list[tuple[str, int, int]],
        list[tuple[str, int, int]], dict[int, dict]]:
    """发现白纸化/常驻戴冠战/近一年活动，返回 (white, crown, event, event_info_by_quest)。"""
    now = int(now if now is not None else time.time())
    basic_wars = _cached_json(
        RAW_DIR / "material_drops_basic_war_JP.json", URL_BASIC_WAR_JP, force)
    white_war = _cached_json(
        RAW_DIR / "material_drops_war401_JP.json",
        URL_WAR_JP.format(wid=WHITE_PAPER_WAR_ID), force)
    white = [("white_paper", qid, phase) for qid, phase in select_white_paper_phases(white_war)]
    crown: list[tuple[str, int, int]] = []
    for w in basic_wars or []:
        if not isinstance(w, dict):
            continue
        label = str(w.get("longName") or "") + str(w.get("name") or "")
        if "冠位戴冠戦" not in label:
            continue
        try:
            wid = int(w.get("id") or 0)
        except (TypeError, ValueError):
            continue
        if wid <= 0:
            continue
        war = _cached_json(
            RAW_DIR / f"material_drops_war_JP_{wid}.json",
            URL_WAR_JP.format(wid=wid), force)
        for qid, phase in select_crown_phases(war):
            crown.append(("crown", qid, phase))
    basic_events = _cached_json(
        RAW_DIR / "material_drops_basic_event_JP.json", URL_BASIC_EVENT_JP, force)
    event: list[tuple[str, int, int]] = []
    event_info_by_quest: dict[int, dict] = {}
    for wid, info in sorted(select_event_war_infos(basic_events, now).items()):
        try:
            war = _cached_json(
                RAW_DIR / f"material_drops_war_JP_{wid}.json",
                URL_WAR_JP.format(wid=wid), force)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                continue  # 未来活动 war 尚未可查
            raise
        for qid, phase in select_event_phases(war):
            event.append(("event", qid, phase))
            event_info_by_quest[qid] = info
    return white, crown, event, event_info_by_quest


def _fetch_phases(targets: list[tuple[str, int, int]], force: bool) -> list[tuple[str, int, int, dict]]:
    PHASE_DIR.mkdir(parents=True, exist_ok=True)

    def one(target):
        cat, qid, phase = target
        path = PHASE_DIR / f"{qid}_{phase}.json"
        return cat, qid, phase, _cached_json(
            path, URL_QUEST_JP.format(qid=qid, phase=phase), force)

    out = []
    workers = max(1, min(8, int(os.environ.get("MATERIAL_DROPS_WORKERS", "6"))))
    errors = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(one, t) for t in targets]
        for fut in concurrent.futures.as_completed(futs):
            try:
                out.append(fut.result())
            except Exception as e:  # noqa: BLE001
                errors.append(e)
    if errors:
        # 任何必需 phase 抓取失败都中止，避免生成缺关卡的半截契约
        raise RuntimeError(f"{len(errors)} 个 quest phase 抓取失败；首个：{errors[0]}")
    out.sort(key=lambda x: (x[1], x[2]))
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
    cn_wars = _cached_json(RAW_DIR / "nice_war.json", URL_WAR_CN, a.force)
    cn_spot_map = build_cn_spot_map(cn_wars)
    basic = _cached_json(RAW_DIR / "material_drops_free_phases_JP.json", URL_FREE_JP, a.force)
    free_targets = [("free", qid, phase) for qid, phase in select_latest_free_phases(basic)]
    now = int(time.time())
    white_targets, crown_targets, event_targets, event_info_by_quest = _discover_special_quests(a.force, now)
    targets = free_targets + white_targets + crown_targets + event_targets
    # 防重：同一 quest 只出现一次（后续若 basic free 也收录白纸化/戴冠战，优先保留更具体类别）
    seen: set[int] = set()
    dedup: list[tuple[str, int, int]] = []
    for t in targets:
        qid = int(t[1])
        if qid in seen:
            continue
        seen.add(qid)
        dedup.append(t)
    targets = dedup
    print(f"收录副本 quest：自由本 {len(free_targets)}、白纸化 {len(white_targets)}、"
          f"常驻戴冠战 {len(crown_targets)}、近一年活动 {len(event_targets)}，"
          f"共 {len(targets)}；抓取 phase 掉落…")
    t0 = time.time()
    phase_items = _fetch_phases(targets, a.force)
    print(f"phase 抓取完成：{len(phase_items)} 个（{time.time() - t0:.1f}s）")
    payload = build_payload(items_cn, items_jp, phase_items, cn_spot_map, event_info_by_quest)
    errs = validate_payload(payload)
    if errs:
        print("✗ 契约校验失败：")
        for e in errs[:20]:
            print("  !", e)
        return 1
    # 条数骤降保护：只比较常驻三类；活动结束/新增不触发保护
    def _perm_counts(pl: dict) -> tuple[int, int]:
        qs = [q for q in (pl.get("quests") or [])
              if q.get("category") in ("free", "white_paper", "crown")]
        return len(qs), sum(len(q.get("drops") or []) for q in qs)

    if old and old.get("quests") and not a.force:
        old_q, old_d = _perm_counts(old)
        new_q, new_d = _perm_counts(payload)
        for key, old_n, new_n in (("常驻quests", old_q, new_q), ("常驻drops", old_d, new_d)):
            if old_n and new_n < old_n * 0.9:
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
