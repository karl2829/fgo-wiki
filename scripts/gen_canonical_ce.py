#!/usr/bin/env python3
"""礼装 canonical：raw CN/JP → entities/craft-essences/{id}.md（单文件）。

双语（中文/日文）、数值一份、进度（国服是否实装）。CN/JP 只作为语言来源，
不生成 CN/JP 目录；只写内容有变化的文件（忽略页脚日期）。
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
from pathlib import Path

WIKI = Path(os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki")))
RAW = WIKI / "raw" / "craft-essences"
SRC = WIKI / "entities" / "craft-essences"
OUT = SRC
MANUAL: set[str] = set()


def _load_generate():
    spec = importlib.util.spec_from_file_location("fgo_generate_ce", WIKI / "scripts" / "generate_ce.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


GEN = _load_generate()


def raw_md(region: str, cid: str):
    p = RAW / region / f"{cid}.json"
    if not p.is_file():
        return None
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    if int(d.get("rarity") or 0) < 3:
        return None
    try:
        return GEN.generate_ce(d)
    except Exception:
        return None


def _load_jp_names() -> dict[str, str]:
    """Atlas JP 导出补的日文名（scripts/fill_ce_jp_names.py 生成）。"""
    p = WIKI / "data" / "ce_names_jp.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("items") or {}
    except Exception:
        return {}


JP_NAMES = _load_jp_names()
DATE_RE = re.compile(r"\*最后更新: \d{4}-\d{2}-\d{2}\*")


def _content_key(text: str) -> str:
    return DATE_RE.sub("*最后更新: DATE*", text)


def _write_if_changed(path: Path, text: str) -> bool:
    if path.is_file():
        old = path.read_text(encoding="utf-8")
        if _content_key(old) == _content_key(text):
            return False
    path.write_text(text, encoding="utf-8")
    return True


def split(text: str):
    lines = text.splitlines()
    head, i = [], 0
    while i < len(lines) and not lines[i].startswith("## "):
        head.append(lines[i]); i += 1
    secs, cur, buf = {}, None, []
    for line in lines[i:]:
        m = re.match(r"^##\s+(.+?)\s*$", line)
        if m:
            if cur: secs[cur] = "\n".join(buf).rstrip()
            cur, buf = m.group(1).strip(), []
        elif cur:
            buf.append(line)
    if cur: secs[cur] = "\n".join(buf).rstrip()
    return head, secs


def kv(body: str):
    d = {}
    for line in body.splitlines():
        m = re.match(r"^\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*$", line)
        if m and m.group(1).strip() not in ("属性", "字段"):
            d[m.group(1).strip()] = m.group(2).strip()
    return d


def build(cid: str, cn=None, jp=None):
    if cn is None:
        cn = raw_md("CN", cid)
    if jp is None:
        jp = raw_md("JP", cid)
    if not cn and not jp:
        return None
    hc, sc = split(cn) if cn else ([], {})
    hj, sj = split(jp) if jp else ([], {})
    cn_name = hc[0].lstrip("# ").strip() if hc else ""
    jp_name = hj[0].lstrip("# ").strip() if hj else ""
    if not jp_name or jp_name == cn_name:
        jp_name = JP_NAMES.get(cid) or jp_name
    name_cn, name_jp = cn_name or jp_name, jp_name or cn_name
    base = kv(sc.get("基础信息", "")) or kv(sj.get("基础信息", ""))
    out = [f"# {name_cn}" + (f"｜{name_jp}" if name_jp != name_cn else ""), ""]
    out.append(f"> **ID**: {base.get('ID', cid)} | **图鉴编号**: {base.get('图鉴编号','')} | "
               f"**星级**: {base.get('星级','')} | **COST**: {base.get('COST','')}")
    out.append(f"> **国服实装**: {'✅ 已实装' if cn else '❌ 未实装'}")
    out += ["", "## 基础", ""]
    out.append(f"- 中文名：{name_cn if cn else '—（未实装，无中文译名）'}")
    out.append(f"- 日文原名：{name_jp}")
    out.append(f"- 类型：{base.get('类型','')}")
    if base.get("等级上限"):
        out.append(f"- 等级上限：{base.get('等级上限')}")
    for title in ("数值",):
        body = sc.get(title) or sj.get(title)
        if body:
            out += ["", f"## {title}", "", body.strip()]
    # 效果
    eff_cn, eff_jp = sc.get("技能效果", ""), sj.get("技能效果", "")
    if eff_cn or eff_jp:
        out += ["", "## 技能效果", ""]
        if eff_cn:
            out += ["### 中文", "", eff_cn.strip(), ""]
        if eff_jp:
            out += ["### 日文", "", eff_jp.strip(), ""]
    # 解说
    lore_cn, lore_jp = sc.get("解说", ""), sj.get("解说", "")
    if lore_cn or lore_jp:
        out += ["", "## 解说", ""]
        if lore_cn:
            out += ["### 中文", "", lore_cn.strip(), ""]
        if lore_jp:
            out += ["### 日文", "", lore_jp.strip(), ""]
    jp_status = "✅ 已收录" if jp else "— 未收录（JP 只补国服没有的礼装）"
    out += ["", "## 进度", "", "| 项目 | 国服状态 | 备注 |", "|---|---|---|",
            f"| 礼装实装 | {'✅ 已实装' if cn else '❌ 未实装'} | |",
            f"| 日文数据 | {jp_status} | |"]
    return "\n".join(out).rstrip() + "\n"


def build_index():
    rows = []
    for p in OUT.glob("*.md"):
        if p.stem == "index" or not p.stem.isdigit():
            continue
        text = p.read_text(encoding="utf-8")
        title = text.splitlines()[0].lstrip("# ").strip() if text else p.stem
        parts = title.split("｜", 1)
        name_cn = parts[0]
        name_jp = parts[1] if len(parts) > 1 else ""
        m = re.search(r"\*\*星级\*\*:\s*(★+)", text)
        rarity = m.group(1) if m else ""
        released = "✅" if "**国服实装**: ✅" in text else "❌"
        rows.append((p.stem, name_cn, name_jp, rarity, released))
    lines = ["# 概念礼装索引", "", "| ID | 中文名 | 日文名 | 稀有度 | 国服状态 |", "|---|---|---|---|---|"]
    for cid, cn, jp, rarity, released in sorted(rows, key=lambda r: int(r[0])):
        lines.append(f"| {cid} | {cn} | {jp} | {rarity} | {released} |")
    (OUT / "index.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    ids = set()
    for region in ("CN", "JP"):
        for p in (RAW / region).glob("*.json"):
            if p.stem not in MANUAL:
                ids.add(p.stem)
    ok = changed = 0
    for cid in sorted(ids, key=lambda x: int(x) if x.isdigit() else 0):
        md = build(cid)
        if md:
            ok += 1
            if _write_if_changed(OUT / f"{cid}.md", md):
                changed += 1
    build_index()
    print(f"✓ canonical CE: {ok} 份（CN/JP 合并，raw 直出；更新 {changed}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
