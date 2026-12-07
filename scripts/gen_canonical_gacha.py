#!/usr/bin/env python3
"""卡池 canonical：CN/JP 同目录单文件；区服 ID 不同，按 ID 各存一份，只标进度。"""
import os,re
from pathlib import Path
W=Path(os.path.expanduser(os.environ.get("FGO_WIKI","~/fgo-wiki")))
S=W/"entities"/"gacha"
n=0
for r in ("CN","JP"):
    for p in (S/r).glob("*.md"):
        if p.stem=="index": continue
        t=p.read_text(encoding="utf-8")
        rel="✅" if r=="CN" else "❌"
        jp="✅" if r=="JP" else "—"
        t=re.sub(r"^# (.+)$", rf"# \1\n\n> **国服实装**: {rel} | **日文数据**: {jp}", t, count=1, flags=re.M)
        (S/p.name).write_text(t,encoding="utf-8"); n+=1
print("✓ canonical gacha:",n)
