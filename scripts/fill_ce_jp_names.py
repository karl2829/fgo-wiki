#!/usr/bin/env python3
"""补礼装日文名（canonical 单文件）。

CN 导出的 ``originalName`` 是国服本地化名（万华镜就是「万华镜」），不能当日文名用；
Atlas JP 导出里才有真名（カレイドスコープ）。本脚本：

  1. 读 ``/tmp/jp_nice_equip.json``（没有就下载 Atlas JP 导出）；
  2. 把 id → 日文名写到 ``data/ce_names_jp.json``（gen_canonical_ce.py 重建时复用）；
  3. 回填 ``entities/craft-essences/*.md`` 的「日文原名」与首行标题。

用法：
    python3 scripts/fill_ce_jp_names.py
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
from pathlib import Path

WIKI = Path(os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki")))
SRC = WIKI / "entities" / "craft-essences"
CACHE = WIKI / "data" / "ce_names_jp.json"
TMP = Path("/tmp/jp_nice_equip.json")
URL = "https://api.atlasacademy.io/export/JP/nice_equip.json"
SCHEMA_VERSION = 1


def load_names() -> dict[str, str]:
    if TMP.is_file():
        raw = json.loads(TMP.read_text(encoding="utf-8"))
    else:
        with urllib.request.urlopen(URL, timeout=300) as r:
            raw = json.loads(r.read().decode("utf-8"))
        TMP.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    out: dict[str, str] = {}
    for it in raw or []:
        cid, name = it.get("id"), (it.get("name") or "").strip()
        if cid and name:
            out[str(cid)] = name
    return out


def main() -> int:
    names = load_names()
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps({"schema_version": SCHEMA_VERSION, "items": names},
                                ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    changed = 0
    for p in sorted(SRC.glob("*.md")):
        if p.stem == "index":
            continue
        jp = names.get(p.stem)
        if not jp:
            continue
        text = p.read_text(encoding="utf-8")
        m = re.search(r"^- 中文名：(.+)$", text, re.M)
        cn = (m.group(1).strip() if m else "")
        if cn.startswith("—"):          # 「—（未实装，无中文译名）」
            cn = ""
        old = re.search(r"^- 日文原名：(.+)$", text, re.M)
        old_jp = (old.group(1).strip() if old else "")
        new_title = f"# {cn}｜{jp}" if cn and cn != jp else f"# {jp}"
        old_title = text.splitlines()[0].strip() if text else ""
        if old_jp == jp and old_title == new_title:
            continue
        text = re.sub(r"^- 日文原名：.*$", lambda _: f"- 日文原名：{jp}",
                      text, count=1, flags=re.M)
        text = re.sub(r"^# .*$", lambda _: new_title, text, count=1, flags=re.M)
        p.write_text(text, encoding="utf-8")
        changed += 1
    print(f"✓ 礼装日文名：{len(names)} 条，回填 {changed} 份 MD → {CACHE.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
