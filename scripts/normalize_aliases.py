#!/usr/bin/env python3
"""把 data/alias_map.json 里「同名从者」的默认别名按编号归位。

问题：alias_map 是按名字做键的，同一名字有多个从者（不同职阶 / 泳装）时，
后加的那位或人工合并很容易让「蓝呆」这类别名挂到编号更大的变体上。

规则（与插件侧 tools/fix_default_aliases.py 保持一致）：
  1. 别名里带职阶词（剑/弓/枪/术/杀/狂/骑/裁/仇/月/降/伪/盾，或英文）→ 按职阶找对应那位
  2. 别名里带变体词（水/泳/兔/圣诞/黑/白/新…）→ 认为有意指变体，不动
  3. 纯数字（图鉴编号）→ 不动
  4. 其余 → 指回编号最小的那位（本体）

用法：
    python3 scripts/normalize_aliases.py --dry-run
    python3 scripts/normalize_aliases.py
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys

WIKI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXCEPTIONS = os.path.join(WIKI, "overrides", "alias_exceptions.json")
RAW = os.path.join(WIKI, "raw", "servants")
ALIAS = os.path.join(WIKI, "data", "alias_map.json")

CLASS_HINTS = {
    "剑": "saber", "saber": "saber", "弓": "archer", "archer": "archer",
    "枪": "lancer", "槍": "lancer", "lancer": "lancer",
    "骑": "rider", "騎": "rider", "rider": "rider",
    "术": "caster", "術": "caster", "caster": "caster",
    "杀": "assassin", "殺": "assassin", "assassin": "assassin",
    "狂": "berserker", "berserker": "berserker",
    "裁": "ruler", "ruler": "ruler", "仇": "avenger", "avenger": "avenger",
    "月": "mooncancer", "mooncancer": "mooncancer",
    "降": "foreigner", "foreigner": "foreigner",
    "伪": "pretender", "偽": "pretender", "pretender": "pretender",
    "盾": "shielder", "shielder": "shielder",
}

VARIANT_WORDS = (
    "水", "泳", "兔", "圣诞", "聖誕", "新", "周年", "狮", "龍", "龙", "神", "魔",
    "妖", "兽", "獸", "幼", "大", "小", "圣", "杯", "夏", "春", "秋", "冬", "旅",
    "祭", "学", "夢", "梦", "嫁", "花", "服", "装", "衣", "忍", "鲸", "貞", "贞",
    "狐", "猫", "貓", "鬼", "王", "娘", "总", "總", "黑", "白",
)


def load_servants() -> tuple[dict, dict]:
    """返回 (id → 规范名, 规范名 → [(cno, id, className)])。

    名字以 raw 里的为准：alias_map 里手写的 name 可能用方括号/日文名，跟 raw 对不上，
    所以先按 id 查到规范名，再用规范名分组。
    """
    name_of: dict = {}
    groups: dict = collections.defaultdict(list)
    for srv in ("CN", "JP"):
        d = os.path.join(RAW, srv)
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
            if sid in name_of:
                continue
            name = (s.get("name") or "").strip()
            if not name:
                continue
            name_of[sid] = name
            groups[name].append((s.get("collectionNo") or 9999, sid,
                                 (s.get("className") or "").lower()))
    return name_of, groups


def class_hint(alias: str) -> str:
    low = alias.lower()
    for word, cls in CLASS_HINTS.items():
        if word in low:
            return cls
    return ""


def load_exceptions() -> set:
    try:
        return set(json.loads(open(EXCEPTIONS, encoding="utf-8").read()).get("keep") or [])
    except Exception:
        return set()


def normalize(am: dict, groups: dict, skip: set | None = None,
              name_of: dict | None = None) -> list:
    """原地修正 am，返回 [(alias, 旧 id, 新 id, 名字)]。"""
    skip = skip or set()
    name_of = name_of or {}
    changed = []
    for alias, ent in list(am.items()):
        if not isinstance(ent, dict) or alias in skip:
            continue
        cur = str(ent.get("id"))
        name = name_of.get(cur) or (ent.get("name") or "").strip()
        members = groups.get(name) or []
        if len(members) < 2:
            continue
        if cur not in {m[1] for m in members}:
            continue                      # 指向不存在的 id，另案处理
        if alias.isdigit():
            continue
        hint = class_hint(alias)
        if hint:
            cands = [m for m in members if m[2] == hint]
            if len(cands) != 1:
                continue
            want = cands[0][1]
        else:
            if any(w in alias for w in VARIANT_WORDS):
                continue
            want = min(members, key=lambda m: m[0])[1]
        if want != cur:
            ent["id"] = want
            if name_of.get(want):
                ent["name"] = name_of[want]
            changed.append((alias, cur, want, name))
    return changed


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    am = json.load(open(ALIAS, encoding="utf-8"))
    name_of, groups = load_servants()
    changed = normalize(am, groups, load_exceptions(), name_of)

    if not changed:
        print("alias_map 没有需要纠正的条目")
        return 0
    print(f"待纠正 {len(changed)} 条：")
    for alias, old, new, name in changed[:60]:
        print(f"  {alias:<14s} {name[:12]:<14s} {old} → {new}")
    if len(changed) > 60:
        print(f"  ……还有 {len(changed) - 60} 条")
    if args.dry_run:
        print("\n(dry-run，未写入)")
        return 0
    with open(ALIAS, "w", encoding="utf-8") as f:
        json.dump(am, f, ensure_ascii=False, indent=2)
    print(f"\n已写回 {ALIAS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
