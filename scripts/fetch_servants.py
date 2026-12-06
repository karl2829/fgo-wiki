#!/usr/bin/env python3
"""国服从者 raw 刷新（ETag 增量）。

以前是「只拉本地没有的 id」，导致已实装强化/改动的从者永远不会更新。
现在用 Atlas 全量导出的 ETag 判断变化，只重拉变化的从者（详见 servant_refresh.py）。

用法：python3 scripts/fetch_servants.py
"""
import os
import sys

WIKI = os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from servant_refresh import refresh  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(refresh(WIKI, "CN"))
