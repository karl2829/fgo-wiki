#!/usr/bin/env python3
"""从 canonical MD 生成 entities/servants/index.md（单表 + 国服状态）。"""
import os
import re
from pathlib import Path

WIKI = Path(os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki")))
DIR = WIKI / "entities" / "servants"


def main() -> int:
    rows = []
    for p in DIR.glob("*.md"):
        if p.stem == "index":
            continue
        t = p.read_text(encoding="utf-8")
        title = t.splitlines()[0].lstrip("# ").strip()
        cn, _, jp = title.partition("｜")
        cno = re.search(r"图鉴编号\*\*:\s*(\d+)", t)
        cls = re.search(r"职阶\*\*:\s*(?:!\[[^\]]*\]\([^)]*\)\s*)?([a-zA-Z_]+)", t)
        stars = t.count("★")
        released = "✅" if "国服实装**: ✅" in t else "❌"
        rows.append((int(cno.group(1)) if cno else 0, p.stem, cn,
                     jp or cn, cls.group(1) if cls else "", stars, released))
    rows.sort(key=lambda x: (x[0], x[1]))
    out = ["# 从者索引", "", f"共 {len(rows)} 位。", "",
           "| 图鉴 | ID | 中文名 | 日文名 | 职阶 | 星级 | 国服状态 |",
           "|---|---|---|---|---|---|---|"]
    for cno, sid, cn, jp, cls, stars, rel in rows:
        out.append(f"| {cno} | {sid} | {cn} | {jp} | {cls} | {'★'*stars} | {rel} |")
    (DIR / "index.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"✓ index: {len(rows)} 行")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
