#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从者素材需求机器契约（raw/servants → data/servant_materials.json）。

来源：``raw/servants/{CN,JP}/{id}.json`` 的
``ascensionMaterials`` / ``skillMaterials`` / ``appendSkillMaterials``。
- 只收录 ``collectionNo > 0`` 的从者；
- 逐字段 CN 优先、缺失/为空回退 JP（每个字段记录实际来源 region）；
- 每个阶段保留 raw 的 ``qp`` 与 ``items[{item.id, amount, item.name}]``；
- ``skill`` / ``append_skill`` 都是**单个技能**口径，不乘数量；
- 阶段不完整、数量非法时失败并保留旧文件。

产物：data/servant_materials.json（schema_version=1）。
规则/验收见 rules/servant_materials.md。只读本地 raw，不联网。
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import sys
from pathlib import Path

WIKI = Path(os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki")))
RAW = WIKI / "raw" / "servants"
OUT = WIKI / "data" / "servant_materials.json"
META = WIKI / "data" / "artifacts_meta.json"
SCHEMA_VERSION = 1
REGIONS = ("CN", "JP")
SECTION_FIELDS = (
    ("ascension", "ascensionMaterials", tuple(range(0, 4))),
    ("skill", "skillMaterials", tuple(range(1, 10))),
    ("append_skill", "appendSkillMaterials", tuple(range(1, 10))),
)


class ContractError(RuntimeError):
    """素材需求契约无法生成或校验失败。"""


def _now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _sha256(payload: dict) -> str:
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:16]


def _load_raws(root: Path = RAW) -> dict[str, dict[str, dict]]:
    """读取 CN/JP raw，只留 collectionNo > 0 的从者。"""
    out: dict[str, dict[str, dict]] = {region: {} for region in REGIONS}
    for region in REGIONS:
        folder = root / region
        if not folder.is_dir():
            continue
        for path in folder.glob("*.json"):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            try:
                cno = int(raw.get("collectionNo") or 0)
            except (TypeError, ValueError):
                continue
            if cno <= 0:
                continue
            out[region][str(raw.get("id") or path.stem)] = raw
    return out


def _usable_stages(raw: dict | None, field: str) -> dict[int, dict]:
    value = (raw or {}).get(field)
    if not isinstance(value, dict):
        return {}
    stages: dict[int, dict] = {}
    for key, row in value.items():
        if not isinstance(row, dict):
            continue
        try:
            stage = int(key)
        except (TypeError, ValueError):
            continue
        stages[stage] = row
    return stages


def _has_stage_data(stages: dict[int, dict]) -> bool:
    """至少一个阶段有 QP 或道具需求才算有数据。"""
    for row in stages.values():
        if row.get("items"):
            return True
        try:
            if int(row.get("qp") or 0) > 0:
                return True
        except (TypeError, ValueError):
            continue
    return False


def _pick_field(cn: dict | None, jp: dict | None, field: str) -> tuple[str, dict[int, dict]]:
    for region, raw in (("CN", cn), ("JP", jp)):
        stages = _usable_stages(raw, field)
        if _has_stage_data(stages):
            return region, stages
    return "", {}


def _build_section(
    cn: dict | None, jp: dict | None, field: str, expected_stages: tuple[int, ...]
) -> dict:
    region, stages = _pick_field(cn, jp, field)
    if not region:
        return {"region": "", "stages": []}
    keys = sorted(stages)
    if keys != list(expected_stages):
        raise ContractError(
            f"{field} 阶段不完整：期望 {list(expected_stages)}，实际 {keys}（来源 {region}）"
        )
    out_stages = []
    for stage in expected_stages:
        row = stages[stage]
        qp = row.get("qp")
        if type(qp) is not int or qp < 0:
            raise ContractError(f"{field}[{stage}] qp 非法：{qp!r}")
        items = []
        seen: set[int] = set()
        raw_items = row.get("items") or []
        if not isinstance(raw_items, list):
            raise ContractError(f"{field}[{stage}] items 不是列表")
        for entry in raw_items:
            if not isinstance(entry, dict):
                raise ContractError(f"{field}[{stage}] items 行非法")
            item = entry.get("item") or {}
            if not isinstance(item, dict):
                raise ContractError(f"{field}[{stage}] item 非法")
            try:
                iid = int(item.get("id") or 0)
            except (TypeError, ValueError):
                iid = 0
            amount = entry.get("amount")
            if iid <= 0 or type(amount) is not int or amount <= 0:
                raise ContractError(
                    f"{field}[{stage}] 道具非法：id={item.get('id')!r} amount={amount!r}"
                )
            if iid in seen:
                raise ContractError(f"{field}[{stage}] 道具重复：{iid}")
            seen.add(iid)
            items.append({
                "id": iid,
                "amount": amount,
                "name": str(item.get("name") or item.get("originalName") or ""),
            })
        out_stages.append({"stage": stage, "qp": qp, "items": items})
    return {"region": region, "stages": out_stages}


def _skill_count(cn: dict | None, jp: dict | None) -> int:
    """当前技能组内技能数：raw skills 的不同 num 个数（CN 优先，空则 JP）。"""
    for raw in (cn, jp):
        nums = set()
        for skill in (raw or {}).get("skills") or []:
            if not isinstance(skill, dict):
                continue
            try:
                num = int(skill.get("num") or 0)
            except (TypeError, ValueError):
                continue
            if num > 0:
                nums.add(num)
        if nums:
            return len(nums)
    return 0


def _append_count(cn: dict | None, jp: dict | None) -> int:
    """可用追加技能数：取 CN raw，CN 无数据时 JP（至少一个非空列表）。"""
    for raw in (cn, jp):
        rows = (raw or {}).get("appendPassive")
        if isinstance(rows, list) and rows:
            return len(rows)
    return 0


def build_payload(cn_raws: dict[str, dict], jp_raws: dict[str, dict]) -> dict:
    """按从者合并素材需求；tests 直接调用纯函数。"""
    ids = set(cn_raws) | set(jp_raws)
    items: dict[str, dict] = {}
    counts = {
        "servants": 0,
        "with_ascension": 0,
        "with_skill": 0,
        "with_append_skill": 0,
        "cn_fields": 0,
        "jp_fields": 0,
    }
    for sid in sorted(ids, key=lambda x: int(x) if str(x).isdigit() else 0):
        cn, jp = cn_raws.get(sid), jp_raws.get(sid)
        if cn is None and jp is None:
            continue
        item = {
            "servant_id": int(sid) if str(sid).isdigit() else sid,
            "skill_count": _skill_count(cn, jp),
            "append_skill_count": _append_count(cn, jp),
        }
        for key, field, expected in SECTION_FIELDS:
            section = _build_section(cn, jp, field, expected)
            item[key] = section
            if section["stages"]:
                counts[f"with_{key}"] += 1
                if section["region"] == "CN":
                    counts["cn_fields"] += 1
                elif section["region"] == "JP":
                    counts["jp_fields"] += 1
        counts["servants"] += 1
        items[str(sid)] = item
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": [f"raw/servants/{region}" for region in REGIONS],
        "desc": "从者灵基再临/技能强化/追加技能强化素材需求",
        "count": len(items),
        "counts": counts,
        "items": items,
    }


def validate_payload(payload: dict) -> list[str]:
    """校验契约结构与字段；返回错误列表（空列表 = 通过）。"""
    errs: list[str] = []
    if not isinstance(payload, dict):
        return ["payload 不是对象"]
    if payload.get("schema_version") != SCHEMA_VERSION:
        errs.append("schema_version 必须为 1")
    items = payload.get("items")
    if not isinstance(items, dict):
        errs.append("items 不是对象")
        items = {}
    if payload.get("count") != len(items):
        errs.append(f"count 与实际条目数不一致：{payload.get('count')} != {len(items)}")
    counts = payload.get("counts")
    if not isinstance(counts, dict):
        errs.append("counts 不是对象")
        counts = {}
    want = {"servants": 0, "with_ascension": 0, "with_skill": 0,
            "with_append_skill": 0, "cn_fields": 0, "jp_fields": 0}
    stage_sets = {key: set(expected) for key, _field, expected in SECTION_FIELDS}
    for sid, item in items.items():
        if not isinstance(item, dict):
            errs.append(f"{sid}: 条目不是对象")
            continue
        want["servants"] += 1
        if str(item.get("servant_id")) != str(sid):
            errs.append(f"{sid}: servant_id 不一致")
        for num_key in ("skill_count", "append_skill_count"):
            if type(item.get(num_key)) is not int or item.get(num_key) < 0:
                errs.append(f"{sid}: {num_key} 非法")
        for key, _field, expected in SECTION_FIELDS:
            section = item.get(key)
            if not isinstance(section, dict):
                errs.append(f"{sid}: 缺少 {key}")
                continue
            region = section.get("region")
            stages = section.get("stages")
            if region not in ("", "CN", "JP"):
                errs.append(f"{sid}.{key}: region 非法")
            if not isinstance(stages, list):
                errs.append(f"{sid}.{key}: stages 不是列表")
                continue
            if not stages:
                if region:
                    errs.append(f"{sid}.{key}: 空阶段却标注了 region")
                continue
            want[f"with_{key}"] += 1
            if region == "CN":
                want["cn_fields"] += 1
            elif region == "JP":
                want["jp_fields"] += 1
            else:
                errs.append(f"{sid}.{key}: 非空阶段缺少 region")
            got = []
            for row in stages:
                if not isinstance(row, dict):
                    errs.append(f"{sid}.{key}: 阶段不是对象")
                    continue
                stage = row.get("stage")
                got.append(stage)
                if type(row.get("qp")) is not int or row.get("qp") < 0:
                    errs.append(f"{sid}.{key}[{stage}]: qp 非法")
                rows = row.get("items")
                if not isinstance(rows, list):
                    errs.append(f"{sid}.{key}[{stage}]: items 不是列表")
                    continue
                seen: set[int] = set()
                for it in rows:
                    if not isinstance(it, dict):
                        errs.append(f"{sid}.{key}[{stage}]: item 不是对象")
                        continue
                    iid, amount = it.get("id"), it.get("amount")
                    if type(iid) is not int or iid <= 0:
                        errs.append(f"{sid}.{key}[{stage}]: item id 非法")
                    if type(amount) is not int or amount <= 0:
                        errs.append(f"{sid}.{key}[{stage}]: item amount 非法")
                    if iid in seen:
                        errs.append(f"{sid}.{key}[{stage}]: item {iid} 重复")
                    seen.add(iid)
                    if not isinstance(it.get("name"), str):
                        errs.append(f"{sid}.{key}[{stage}]: item name 不是字符串")
            if got != list(expected) or set(got) != stage_sets[key]:
                errs.append(f"{sid}.{key}: 阶段集合/顺序不合法：{got}")
    for key, value in want.items():
        if counts.get(key) != value:
            errs.append(f"counts.{key} 不一致：声明 {counts.get(key)}，实际 {value}")
    return errs


def count_drop_blocked(old_count: int | None, new_count: int) -> bool:
    """新条数比旧条数少 10% 及以上时阻止覆盖。"""
    if not old_count:
        return False
    return new_count * 10 <= old_count * 9


def write_meta(payload: dict) -> None:
    try:
        meta = json.loads(META.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        meta = {"schema_version": 1, "artifacts": {}}
    meta.setdefault("artifacts", {})["servant_materials.json"] = {
        "count": payload.get("count"),
        "counts": payload.get("counts") or {},
        "generated_at": payload.get("generated_at"),
        "sha256": _sha256(payload),
    }
    meta["generated_at"] = payload.get("generated_at") or _now()
    tmp = META.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(META)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只校验现有契约，不写文件")
    ap.add_argument("--force", action="store_true", help="忽略条数骤降保护")
    a = ap.parse_args(argv)

    if a.check:
        if not OUT.is_file():
            print(f"✗ 找不到 {OUT}")
            return 1
        try:
            payload = json.loads(OUT.read_text(encoding="utf-8"))
        except ValueError as e:
            print(f"✗ 解析失败 {OUT}: {e}")
            return 1
        errs = validate_payload(payload)
        print(f"{'✓' if not errs else '✗'} servant_materials.json: {payload.get('counts')}")
        for e in errs[:20]:
            print("  !", e)
        return 1 if errs else 0

    raws = _load_raws()
    if not raws["CN"] and not raws["JP"]:
        print("✗ 找不到 raw/servants/{CN,JP} 数据")
        return 1
    try:
        payload = build_payload(raws["CN"], raws["JP"])
    except ContractError as e:
        print(f"✗ 生成失败：{e}")
        return 1

    errs = validate_payload(payload)
    if errs:
        print("✗ 契约校验失败，保留旧文件")
        for e in errs[:20]:
            print("  !", e)
        return 1

    if not a.force:
        old_count = None
        if OUT.is_file():
            try:
                old = json.loads(OUT.read_text(encoding="utf-8"))
                old_count = int(old.get("count") or 0)
            except (OSError, ValueError, TypeError):
                old_count = None
        if count_drop_blocked(old_count, payload["count"]):
            print(
                f"✗ 从者条数骤降：{old_count} → {payload['count']}（保留旧产物；"
                "确认后用 --force）"
            )
            return 1

    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                   encoding="utf-8")
    tmp.replace(OUT)
    write_meta(payload)
    print(f"✓ servant_materials: {payload['count']} 位从者")
    print(f"  counts: {payload['counts']}")
    print(f"  → {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
