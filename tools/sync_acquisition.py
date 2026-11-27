#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 Mooncell 拉「英灵图鉴/数据」「礼装图鉴/数据」，生成获取途径快照。

两个页面各自包含全部从者/礼装的获取途径字段（method / type），
一次请求即可拿全，不用逐条抓实体页，对 Mooncell 压力最小。

用法：
    python tools/sync_acquisition.py            # 用缓存（有的话）
    python tools/sync_acquisition.py --force    # 重新拉取（约 2 次请求，间隔 3s）
"""
from __future__ import annotations

import argparse
import json
import re
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

WIKI = Path(__file__).resolve().parent.parent
OUT = WIKI / "raw" / "acquisition"
API = "https://fgo.wiki/api.php"
UA = "FGOUID/0.1 (FGO data sync; contact: karl@local)"
SLEEP = 3.0                      # 请求间隔，别把人家站打疼

SERVANT_PAGE = "英灵图鉴/数据"
CE_PAGE = "礼装图鉴/数据"


def fetch_wikitext(page: str) -> str:
    url = f"{API}?action=parse&page={quote(page)}&prop=wikitext&format=json"
    req = Request(url, headers={"User-Agent": UA})
    with urlopen(req, timeout=60) as r:
        d = json.load(r)
    if "error" in d:
        raise RuntimeError(f"{page}: {d['error']}")
    return d["parse"]["wikitext"]["*"]


def parse_records(text: str, fields: tuple[str, ...]) -> list[dict]:
    """页面是「id=…\\nkey=value」的扁平记录，按空行分隔。"""
    out = []
    pat = re.compile(r"^(%s)=(.*)$" % "|".join(fields), re.M)
    for block in re.split(r"\n\s*\n", text):
        d = dict(pat.findall(block))
        if d.get("id", "").strip().isdigit():
            out.append({k: v.strip() for k, v in d.items()})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)

    jobs = [
        ("servants", SERVANT_PAGE, ("id", "name_cn", "name_jp", "name_en", "name_link", "name_other", "method", "tag")),
        ("ces", CE_PAGE, ("id", "name", "name_link", "name_other", "type", "event", "tag")),
    ]
    meta = {"fetched_at": datetime.now().isoformat(timespec="seconds"), "source": "Mooncell", "pages": {}}
    for name, page, fields in jobs:
        cache = OUT / f"{name}_page.txt"
        if a.force or not cache.is_file():
            time.sleep(SLEEP)
            cache.write_text(fetch_wikitext(page), encoding="utf-8")
        rows = parse_records(cache.read_text(encoding="utf-8"), fields)
        (OUT / f"{name}.json").write_text(
            json.dumps({r["id"]: r for r in rows}, ensure_ascii=False, indent=1), encoding="utf-8")
        meta["pages"][name] = {"page": page, "count": len(rows), "keys": list(fields)}
        print(f"{name}: {len(rows)} 条 ← {page}")
    (OUT / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
