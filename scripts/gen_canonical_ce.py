#!/usr/bin/env python3
"""礼装 canonical：CN/JP 两份 MD 合并为 entities/craft-essences/{id}.md（单文件）。

双语（中文/日文）、数值一份、进度（国服是否实装）。JP 目录是补充集，
CN-only 的礼装标「日服状态未知」。
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

WIKI = Path(os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki")))
SRC = WIKI / "entities" / "craft-essences"
OUT = SRC
MANUAL: set[str] = set()


def _load_jp_names() -> dict[str, str]:
    """Atlas JP 导出补的日文名（scripts/fill_ce_jp_names.py 生成）。"""
    p = WIKI / "data" / "ce_names_jp.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("items") or {}
    except Exception:
        return {}


JP_NAMES = _load_jp_names()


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


def build(cid: str):
    cn = (SRC / "CN" / f"{cid}.md").read_text(encoding="utf-8") if (SRC / "CN" / f"{cid}.md").is_file() else None
    jp = (SRC / "JP" / f"{cid}.md").read_text(encoding="utf-8") if (SRC / "JP" / f"{cid}.md").is_file() else None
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
    jp_status = "✅ 已收录" if jp else "— 未收录（JP 目录是补充集）"
    out += ["", "## 进度", "", "| 项目 | 国服状态 | 备注 |", "|---|---|---|",
            f"| 礼装实装 | {'✅ 已实装' if cn else '❌ 未实装'} | |",
            f"| 日文数据 | {jp_status} | |"]
    return "\n".join(out).rstrip() + "\n"


def main():
    ids = set()
    for region in ("CN", "JP"):
        ids |= {p.stem for p in (SRC / region).glob("*.md") if p.stem != "index"}
    ok = 0
    for cid in sorted(ids, key=lambda x: int(x) if x.isdigit() else 0):
        md = build(cid)
        if md:
            (OUT / f"{cid}.md").write_text(md, encoding="utf-8")
            ok += 1
    print(f"✓ canonical CE: {ok} 份（CN/JP 合并）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
