#!/usr/bin/env python3
"""日服从者 raw 刷新（ETag 增量）。

以前不在每日流水线里、而且只补新 id；现在纳入每日同步，用 ETag 判断变化，
只重拉变化的日服从者（待强化/日服卡依赖此数据）。

用法：python3 scripts/fetch_jp_servants.py
"""
import os
import sys

WIKI = os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from servant_refresh import refresh  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(refresh(WIKI, "JP"))
