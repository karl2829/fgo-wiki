#!/usr/bin/env python3
"""重建从者 ID 映射（data/servant_id_map.json）。MD 由 gen_canonical_servants.py 负责。"""
import json
import os
from pathlib import Path

WIKI = Path(os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki")))
RAW = WIKI / "raw" / "servants"
OUT = WIKI / "data" / "servant_id_map.json"


def main() -> int:
    id_map = {}
    seen = set()
    for region in ("CN", "JP"):
        for fp in sorted((RAW / region).glob("*.json")):
            try:
                d = json.loads(fp.read_text(encoding="utf-8"))
            except Exception:
                continue
            sid = str(d.get("id") or fp.stem)
            cno = int(d.get("collectionNo") or 0)
            if cno <= 0 or sid in seen:
                continue
            seen.add(sid)
            id_map[sid] = {"name": d.get("name") or "",
                           "name_jp": d.get("originalName") or d.get("name") or "",
                           "collectionNo": cno,
                           "className": d.get("className") or ""}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(id_map, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"✓ servant_id_map: {len(id_map)} 条 → {OUT.relative_to(WIKI)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
