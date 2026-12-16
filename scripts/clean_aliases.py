#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""清理内置别名（alias_map.json），保证一个别名只命中一个从者。

规则（2026-12-09 定）：
1. 别名等于任何从者的正式名（中/日文）→ 删除（正式名仍可搜索）。
2. 拼音简写/缩写（纯小写 ASCII，且不在官方英文名白名单）→ 删除。
3. 一个别名指向多个从者：
   - 同一角色的不同形态（去掉〔〕/（）后的基础名相同）→ 指向「本体」（图鉴编号最小）。
   - 跨角色（基础名不同，包括「阿尔托莉雅」这种跨形态同名）→ 删除，不猜。
4. 数字别名保留（不会退化成图鉴编号查询）。
5. 单目标别名保留。

用法：
    python3 scripts/clean_aliases.py --dry-run
    python3 scripts/clean_aliases.py
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sys

WIKI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ALIAS = os.path.join(WIKI, "data", "alias_map.json")
RAW = os.path.join(WIKI, "raw", "servants")

# 官方英文名/作品专有词：不按拼音缩写处理
EN_KEEP = {
    "bb", "bba", "cba", "alter", "santa", "san", "the", "lily", "nobu",
    "golden", "stella", "faker", "passionlip", "kingprotea", "meltryllis",
    "kazuradrop", "phantasmoon",
}
_SUFFIX = re.compile(r"[〔（(].*?[〕）)]|[／/].*$")


def base_name(name: str) -> str:
    t = (name or "").strip()
    t = _SUFFIX.sub("", t).strip(" 　·・")
    return t


def is_pinyin(alias: str) -> bool:
    return bool(re.fullmatch(r"[a-z]{2,}", alias)) and alias not in EN_KEEP


def _add_title_names(names: set[str], path: str) -> None:
    """实体 MD 第一行「# 中文名｜日文名」→ 正式名集合。"""
    try:
        with open(path, encoding="utf-8") as f:
            first = f.readline().lstrip("# ").strip()
    except OSError:
        return
    for part in first.split("｜"):
        if part.strip():
            names.add(part.strip().casefold())


def load_servants():
    """id → (name, cno)；name 集合用于正式名判定（含礼装/御主衣服）。"""
    info: dict[str, tuple[str, int]] = {}
    names: set[str] = set()
    for region in ("CN", "JP"):
        d = os.path.join(RAW, region)
        if not os.path.isdir(d):
            continue
        for fn in os.listdir(d):
            if not fn.endswith(".json"):
                continue
            try:
                s = json.load(open(os.path.join(d, fn), encoding="utf-8"))
            except Exception:
                continue
            sid = str(s.get("id") or fn[:-5])
            nm = (s.get("name") or "").strip()
            if not nm:
                continue
            cno = s.get("collectionNo") or 0
            try:
                cno = int(cno)
            except (TypeError, ValueError):
                cno = 0
            if sid not in info:
                info[sid] = (nm, cno)
            names.add(nm.casefold())

    # canonical 从者标题也纳入正式名（含 JP-only 中文试译名）
    svt_dir = os.path.join(WIKI, "entities", "servants")
    if os.path.isdir(svt_dir):
        for fn in os.listdir(svt_dir):
            if fn.endswith(".md") and fn != "index.md":
                _add_title_names(names, os.path.join(svt_dir, fn))

    # 礼装/御主衣服的正式名也算：别名不能和任何实体正式名重名
    for fn in ("ce_names.json", "ce_names_jp.json"):
        try:
            data = json.load(open(os.path.join(WIKI, "data", fn), encoding="utf-8"))
        except Exception:
            continue
        for v in (data.get("items") or {}).values():
            if isinstance(v, str) and v.strip():
                names.add(v.strip().casefold())
    for d in ("craft-essences", "mystic-codes"):
        p = os.path.join(WIKI, "entities", d)
        if os.path.isdir(p):
            for fn in os.listdir(p):
                if fn.endswith(".md") and fn != "index.md":
                    _add_title_names(names, os.path.join(p, fn))
    return info, names


def pick_body(ids: list[str], info: dict[str, tuple[str, int]]) -> str:
    """本体：有图鉴编号的优先，编号小的优先，再按 id。"""
    def key(sid: str):
        nm, cno = info.get(sid, ("", 0))
        return (0 if cno > 0 else 1, cno if cno > 0 else 10**9, int(sid) if sid.isdigit() else 10**9)
    return sorted(ids, key=key)[0]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--report", default="")
    a = ap.parse_args()

    raw = json.load(open(ALIAS, encoding="utf-8"))
    info, formal = load_servants()
    out: dict[str, dict] = {}
    reasons = collections.Counter()
    dropped: list[tuple[str, str]] = []
    retargeted: list[tuple[str, str, list[str]]] = []

    for alias, v in raw.items():
        items = v if isinstance(v, list) else [v]
        ids = [str(i.get("id")) for i in items if isinstance(i, dict) and i.get("id")]
        ids = [i for i in dict.fromkeys(ids) if i in info]
        if not ids:
            reasons["unknown_target"] += 1
            dropped.append((alias, "unknown_target"))
            continue
        if alias.casefold() in formal:
            reasons["formal_name"] += 1
            dropped.append((alias, "formal_name"))
            continue
        if is_pinyin(alias):
            reasons["pinyin"] += 1
            dropped.append((alias, "pinyin"))
            continue
        if len(ids) == 1:
            out[alias] = {"id": ids[0], "name": info[ids[0]][0]}
            continue

        names = [info[i][0] for i in ids]
        bases = {base_name(n) for n in names}
        if len(bases) == 1:
            chosen = pick_body(ids, info)
        else:
            reasons["ambiguous"] += 1
            dropped.append((alias, "ambiguous:" + "/".join(names[:4])))
            continue
        out[alias] = {"id": chosen, "name": info[chosen][0]}
        retargeted.append((alias, chosen, names))

    print(f"别名 {len(raw)} → {len(out)}；删除 {len(dropped)}；改指向 {len(retargeted)}")
    for k, n in reasons.most_common():
        print(f"  {k}: {n}")
    if a.report:
        with open(a.report, "w", encoding="utf-8") as f:
            f.write("# 别名清理报告\n\n## 删除\n\n| 别名 | 原因 |\n|---|---|\n")
            for al, why in dropped:
                f.write(f"| {al} | {why} |\n")
            f.write("\n## 改指向本体\n\n| 别名 | 指向 | 原目标 |\n|---|---|---|\n")
            for al, sid, names in retargeted:
                f.write(f"| {al} | {info[sid][0]} | {'、'.join(names)} |\n")
        print(f"报告 → {a.report}")
    if not a.dry_run:
        json.dump(out, open(ALIAS, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        print(f"已写入 {ALIAS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
