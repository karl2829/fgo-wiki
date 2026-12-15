#!/usr/bin/env python3
"""活动 canonical：raw → entities/events/{id}.md（单文件，双语/进度/双档期）。

只重生成「canonical 缺失 / raw 比 canonical 新」的活动，避免每日把 300+ 份
文件按当天日期重写。旧 CN/JP 目录不再生成。
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
from pathlib import Path

WIKI = Path(os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki")))
RAW = WIKI / "raw" / "events"
OUT = WIKI / "entities" / "events"
DATE_RE = re.compile(r"\*最后更新: \d{4}-\d{2}-\d{2}\*")


def _load_fetch():
    spec = importlib.util.spec_from_file_location("fgo_fetch_events", WIKI / "scripts" / "fetch_events.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


FETCH = _load_fetch()


def _content_key(text: str) -> str:
    return DATE_RE.sub("*最后更新: DATE*", text)


def _write_if_changed(path: Path, text: str) -> bool:
    if path.is_file():
        old = path.read_text(encoding="utf-8")
        if _content_key(old) == _content_key(text):
            return False
    path.write_text(text, encoding="utf-8")
    return True


def raw_md(region: str, eid: str):
    p = RAW / region / f"{eid}.json"
    if not p.is_file():
        return None
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    full = any(k in d for k in ("warIds", "shop", "eventAdds", "rewards"))
    try:
        md = FETCH.generate_full(d) if full else FETCH.generate_brief(d)
    except Exception:
        md = FETCH.generate_brief(d)
    # 去掉 brief/full 自带的页脚（canonical 自己会加进度）
    return re.sub(r"\n---\n+\*数据来源:.*\Z", "", md, flags=re.S)


def split(t):
    head, i = [], 0
    lines = t.splitlines()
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


def kv(b):
    d = {}
    for line in b.splitlines():
        m = re.match(r"^\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*$", line)
        if m and m.group(1).strip() not in ("属性", "字段"):
            d[m.group(1).strip()] = m.group(2).strip()
    return d


def build(eid: str):
    cn = raw_md("CN", eid)
    jp = raw_md("JP", eid)
    if not cn and not jp:
        return None
    hc, sc = split(cn) if cn else ([], {})
    hj, sj = split(jp) if jp else ([], {})
    cn_name = (hc[0].lstrip("# ").strip() if hc else "")
    jp_name = (hj[0].lstrip("# ").strip() if hj else "")
    bcn, bjp = kv(sc.get("基础信息", "")), kv(sj.get("基础信息", ""))
    base = bcn or bjp
    out = [f"# {cn_name or jp_name}" + (f"｜{jp_name}" if jp_name and jp_name != cn_name else ""), "",
           f"> **ID**: {base.get('ID', eid)} | **类型**: {base.get('类型', '')}",
           f"> **国服实装**: {'✅ 已实装' if cn else '❌ 未实装'}"]
    out += ["", "## 基础", "", f"- 中文名：{cn_name or '—（未实装）'}", f"- 日文原名：{jp_name or '—'}",
            f"- 类型：{base.get('类型', '')}"]
    if base.get("短名"):
        out.append(f"- 短名：{base.get('短名')}")
    out += ["", "## 档期", "", "| 项目 | 国服 | 日服 |", "|---|---|---|"]
    for k in ("公告时间", "开始时间", "结束时间"):
        out.append(f"| {k} | {bcn.get(k, '—')} | {bjp.get(k, '—')} |")
    titles = list(sc) + [k for k in sj if k not in sc]
    for title in titles:
        if title == "基础信息":
            continue
        bc, bj = sc.get(title), sj.get(title)
        if bc or bj:
            out += ["", f"## {title}", ""]
            if bc: out += ["### 中文", "", bc.strip(), ""]
            if bj: out += ["### 日文", "", bj.strip(), ""]
    out += ["", "## 进度", "", "| 项目 | 国服状态 | 备注 |", "|---|---|---|",
            f"| 活动实装 | {'✅ 已实装' if cn else '❌ 未实装'} | |",
            f"| 日文数据 | {'✅ 已收录' if jp else '— 未收录'} | |"]
    return "\n".join(out).rstrip() + "\n"


def main():
    ids = set()
    for region in ("CN", "JP"):
        ids |= {p.stem for p in (RAW / region).glob("*.json")}
    ok = changed = 0
    for eid in sorted(ids, key=lambda x: int(x) if x.isdigit() else 0):
        out_path = OUT / f"{eid}.md"
        need = not out_path.is_file()
        if not need:
            canon_mtime = out_path.stat().st_mtime
            need = any((RAW / r / f"{eid}.json").is_file()
                       and (RAW / r / f"{eid}.json").stat().st_mtime > canon_mtime
                       for r in ("CN", "JP"))
        if not need:
            continue
        md = build(eid)
        if md:
            ok += 1
            if _write_if_changed(out_path, md):
                changed += 1
    print(f"✓ canonical events: 重建 {ok} 份，实际更新 {changed} 份（raw 直出）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
