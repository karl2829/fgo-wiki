#!/usr/bin/env python3
"""从者 raw 增量刷新（CN/JP 共用）：用 Atlas 全量导出的 ETag 判断有没有变。

为什么不用「每天全量拉 487 个从者」：JP raw 约 173MB（lore=true），每天拉一遍太重。
Atlas 提供 ``export/{region}/nice_servant.json``（约 67MB，含技能/宝具，无 lore），带
``ETag`` / ``Last-Modified``，游戏更新时才会变：

1. 每天对导出做**条件请求**（If-None-Match）：304 → 直接结束（KB 级流量）；
2. 200 → 下载导出，和本地 raw 的「技能/宝具版本签名」对比，只找出**变化的从者**；
3. 对变化的 id 用 ``nice/{region}/servant/{id}?lore=true`` 单条重拉（保留 lore/语音）；
4. 状态存 ``data/servant_sync_state_{region}.json``（etag + 每个 id 的签名）。

这样：普通日子 1 个小请求；游戏更新日 67MB + 几条单条请求。
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request

UA = "fgo-wiki-updater"
INTERVAL = 0.6
TIMEOUT = 300

REGIONS = {
    "CN": {
        "dir": "raw/servants/CN",
        "state": "data/servant_sync_state_CN.json",
        "export": "https://api.atlasacademy.io/export/CN/nice_servant.json",
        "nice": "https://api.atlasacademy.io/nice/CN/servant/{sid}?lore=true",
    },
    "JP": {
        "dir": "raw/servants/JP",
        "state": "data/servant_sync_state_JP.json",
        "export": "https://api.atlasacademy.io/export/JP/nice_servant.json",
        "nice": "https://api.atlasacademy.io/nice/JP/servant/{sid}?lore=true",
    },
}


def sig(d: dict) -> str:
    """从者「数据版本」签名：技能/宝具版本、灵衣、名称/图鉴号变了就算变。

    导出和单条 raw（lore）里这些字段都在，所以能直接对比。
    """
    skills = tuple(sorted(
        (int(s.get("num") or 0), int(s.get("priority") or 0),
         int(s.get("strengthStatus") or 0), int(s.get("condQuestId") or 0),
         s.get("id"))
        for s in d.get("skills") or []))
    nps = tuple(sorted(
        (int(n.get("num") or 0),
         tuple(sorted(int(v.get("priority") or 0) for v in (n.get("npSvts") or [n]))),
         n.get("id"))
        for n in d.get("noblePhantasms") or []))
    costumes = tuple(sorted((d.get("extraAssets") or {}).get("charaGraphChange") or {}))
    blob = json.dumps(
        [d.get("id"), d.get("collectionNo"), d.get("name"), d.get("className"),
         d.get("rarity"), skills, nps, costumes], ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:16]


def _get(url: str, etag: str | None = None, attempts: int = 3) -> tuple[int, bytes, dict]:
    headers = {"User-Agent": UA}
    if etag:
        headers["If-None-Match"] = etag
    req = urllib.request.Request(url, headers=headers)
    last: Exception | None = None
    for i in range(1, max(1, int(attempts)) + 1):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return r.status, r.read(), {k.lower(): v for k, v in r.headers.items()}
        except urllib.error.HTTPError as e:
            if e.code == 304:
                return 304, b"", {k.lower(): v for k, v in e.headers.items()}
            last = e
        except Exception as e:  # noqa: BLE001 - 网络错误/SSL EOF 重试
            last = e
        if i < attempts:
            wait = min(20, 2 * i)
            print(f"  ↻ 请求失败（{type(last).__name__}: {last}），{wait}s 后重试 {i}/{attempts}")
            time.sleep(wait)
    if last is not None:
        raise last
    raise RuntimeError("request failed without exception")


def _load_state(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_state(path: str, state: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False)
    os.replace(tmp, path)


def _local_sigs(wiki: str, raw_dir: str) -> dict[str, str]:
    """首次运行时从本地 raw 现算签名（之后走状态缓存）。"""
    out = {}
    if not os.path.isdir(raw_dir):
        return out
    for name in os.listdir(raw_dir):
        if not name.endswith(".json"):
            continue
        sid = name[:-5]
        try:
            with open(os.path.join(raw_dir, name), encoding="utf-8") as f:
                out[sid] = sig(json.load(f))
        except Exception:
            continue
    return out


def refresh(wiki: str, region: str) -> int:
    cfg = REGIONS[region]
    raw_dir = os.path.join(wiki, cfg["dir"])
    state_path = os.path.join(wiki, cfg["state"])
    os.makedirs(raw_dir, exist_ok=True)
    state = _load_state(state_path)
    etag = state.get("etag")

    print(f"[{region}] 检查更新…")
    try:
        status, body, headers = _get(cfg["export"], etag)
    except Exception as e:  # noqa: BLE001
        print(f"  ✗ 导出请求失败：{type(e).__name__}: {e}")
        return 1
    if status == 304:
        print("  ✓ 无变化（304）")
        state["checked_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        _save_state(state_path, state)
        return 0

    print(f"  导出有变化，下载 {len(body) / 1024 / 1024:.1f}MB，解析…")
    export = json.loads(body.decode("utf-8"))
    exp_sigs = {str(e.get("id")): sig(e) for e in export if e.get("id")}
    print(f"  导出 {len(exp_sigs)} 位从者")

    local_sigs = state.get("sigs") or _local_sigs(wiki, raw_dir)
    updated = state.get("updated") if isinstance(state.get("updated"), dict) else {}
    changed = [sid for sid, s in exp_sigs.items()
               if sid in local_sigs and local_sigs[sid] != s]
    new = [sid for sid in exp_sigs if sid not in local_sigs]
    todo = sorted(new + changed, key=lambda x: int(x))
    print(f"  新增 {len(new)}，变化 {len(changed)}，待重拉 {len(todo)}")

    ok, fail = 0, []
    for i, sid in enumerate(todo, 1):
        try:
            _s, data, _h = _get(cfg["nice"].format(sid=sid))
            with open(os.path.join(raw_dir, f"{sid}.json"), "wb") as f:
                f.write(data)
            ok += 1
            print(f"    [{i}/{len(todo)}] {sid} ✓")
        except Exception as e:  # noqa: BLE001
            fail.append(sid)
            print(f"    [{i}/{len(todo)}] {sid} ✗ {type(e).__name__}")
        time.sleep(INTERVAL)

    # 成功重拉的用导出签名，失败的保留旧签名（下次继续）
    today = time.strftime("%Y-%m-%d")
    for sid in todo:
        if sid not in fail:
            local_sigs[sid] = exp_sigs[sid]
            if sid in new or sid in changed:
                updated[sid] = today
    state.update({
        "etag": headers.get("etag") or etag,
        "last_modified": headers.get("last-modified") or state.get("last_modified"),
        "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "sigs": local_sigs,
        "updated": updated,
        "last_run": {"new": len(new), "changed": len(changed), "fetched": ok,
                     "failed": fail},
    })
    _save_state(state_path, state)
    print(f"  完成：重拉 {ok}，失败 {len(fail)}")
    return 0 if not fail else 1
