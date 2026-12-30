#!/usr/bin/env python3
"""从者实装日期与 wiki 资料最近更新时间（供 canonical MD / 数据契约共享）。

字段口径：
- ``cn_release_at`` / ``jp_release_at``：该服从者首次可获得的日期（国服/日服）；
  优先使用 ``overrides/servant_dates.json``，其余从卡池/活动/主线等公开数据推导。
  Atlas 从者接口本身没有 createdAt/releaseDate；从者的 ``collectionNo`` 只代表图鉴序号。
  日服找不到明确来源时按国服日期与已知服务器档期差回推，并标记 ``jp_release_estimated``。
- ``updated_at``：wiki 该从者资料最后一次 CN/JP raw 同步或内容变更日期，来自
  ``data/servant_sync_state_{CN,JP}.json`` 的 ``updated`` 映射（`servant_refresh.py` 维护）。

产物：``data/servant_dates.json``（schema_version=1）。
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import re
import unicodedata
from pathlib import Path

SCHEMA_VERSION = 1
CN_LAUNCH = "2016-09-29"
JP_LAUNCH = "2015-07-30"
CN_TZ = dt.timezone(dt.timedelta(hours=8))
JP_TZ = dt.timezone(dt.timedelta(hours=9))

SOURCE = [
    "overrides/servant_dates.json",
    "raw/atlas/nice_gacha.json",
    "raw/atlas/nice_gacha_JP.json",
    "raw/atlas/nice_event_CN.json",
    "raw/atlas/nice_event_JP.json",
    "raw/gacha/gacha_raw.json",
    "data/servant_sync_state_CN.json",
    "data/servant_sync_state_JP.json",
]


def _wiki(wiki=None) -> Path:
    if wiki is not None:
        return Path(wiki)
    return Path(os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki")))


def _read(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return default


def _parse_date(value) -> dt.date | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return dt.date.fromisoformat(text[:10])
    except ValueError:
        return None


def _date_from_ts(ts, tz: dt.tzinfo) -> dt.date | None:
    try:
        n = int(ts or 0)
    except (TypeError, ValueError):
        return None
    if n <= 0:
        return None
    return dt.datetime.fromtimestamp(n, tz=tz).date()


def _norm_name(value: str) -> str:
    """日文从者名/卡池名归一化：全半角、标点、空白差异不应影响匹配。"""
    text = unicodedata.normalize("NFKC", str(value or ""))
    return re.sub(r"[^0-9A-Za-z\u3040-\u30ff\u3400-\u9fff]", "", text)


def _iter_servants(wiki: Path, region: str):
    root = wiki / "raw" / "servants" / region
    if not root.is_dir():
        return
    for path in sorted(root.glob("*.json")):
        try:
            yield path.stem, json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue


def _cno_to_sids(wiki: Path) -> dict[int, list[str]]:
    out: dict[int, list[str]] = {}
    for region in ("CN", "JP"):
        for sid, data in _iter_servants(wiki, region):
            try:
                cno = int((data or {}).get("collectionNo") or 0)
            except (TypeError, ValueError):
                cno = 0
            if cno:
                out.setdefault(cno, [])
                if sid not in out[cno]:
                    out[cno].append(sid)
    return out


def _event_dates(events, tz: dt.tzinfo) -> dict[str, dt.date]:
    """活动从者加入日期（只认 join/directJoin；condJoin 是活动加成，不是实装）。"""
    out: dict[str, dt.date] = {}
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        event_day = _date_from_ts(ev.get("startedAt"), tz)
        for svt in ev.get("svts") or []:
            if not isinstance(svt, dict):
                continue
            if str(svt.get("type") or "") not in ("join", "directJoin"):
                continue
            sid = str(int(svt.get("svtId") or 0))
            day = _date_from_ts(svt.get("startedAt"), tz) or event_day
            if sid != "0" and day and (sid not in out or day < out[sid]):
                out[sid] = day
    return out


def _cn_public_dates(wiki: Path, cno_to_sids: dict[int, list[str]]) -> dict[str, dt.date]:
    out: dict[str, dt.date] = {}
    # Mooncell CN 历史卡池（按图鉴号列 UP 从者）
    gachas = (_read(wiki / "raw/gacha/gacha_raw.json", {}) or {}).get("gachas") or {}
    if isinstance(gachas, dict):
        for g in gachas.values():
            if not isinstance(g, dict) or g.get("region") != "CN":
                continue
            day = _parse_date(g.get("start_date"))
            if not day:
                continue
            for cno in g.get("servant_ids") or []:
                try:
                    cno_i = int(cno)
                except (TypeError, ValueError):
                    continue
                for sid in cno_to_sids.get(cno_i, []):
                    if sid not in out or day < out[sid]:
                        out[sid] = day
    # Atlas CN 卡池（现代卡池带 featuredSvtIds，可直接给内部 ID）
    for g in _read(wiki / "raw/atlas/nice_gacha.json", []) or []:
        if not isinstance(g, dict):
            continue
        day = _date_from_ts(g.get("openedAt"), CN_TZ)
        if not day:
            continue
        for sid in g.get("featuredSvtIds") or []:
            sid = str(int(sid))
            if sid not in out or day < out[sid]:
                out[sid] = day
    # CN 活动从者（赠送/活动加入）
    events = _read(wiki / "raw/atlas/nice_event_CN.json", []) or []
    for sid, day in _event_dates(events, CN_TZ).items():
        if sid not in out or day < out[sid]:
            out[sid] = day
    return out


def _jp_data(wiki: Path):
    """返回 (活动加入日期, 首次 featured 日期, [(卡池名归一化, 开启日期)])。"""
    events = _read(wiki / "raw/atlas/nice_event_JP.json", []) or []
    event_dates = _event_dates(events, JP_TZ)
    gachas = _read(wiki / "raw/atlas/nice_gacha_JP.json", []) or []
    featured: dict[str, dt.date] = {}
    named: list[tuple[str, dt.date]] = []
    for g in gachas:
        if not isinstance(g, dict):
            continue
        day = _date_from_ts(g.get("openedAt"), JP_TZ)
        if not day:
            continue
        name = _norm_name(g.get("name") or "")
        if name:
            named.append((name, day))
        for sid in g.get("featuredSvtIds") or []:
            sid = str(int(sid))
            if sid not in featured or day < featured[sid]:
                featured[sid] = day
    return event_dates, featured, named


def _overrides(wiki: Path) -> dict:
    data = _read(wiki / "overrides/servant_dates.json", {}) or {}
    items = data.get("items") if isinstance(data, dict) else None
    return items if isinstance(items, dict) else {}


def _event_lag_pairs(wiki: Path):
    """CN/JP 同一活动 ID 的开服档期差，用于推估没有明确来源的日服日期。"""
    cn = {int(e.get("id")): _date_from_ts(e.get("startedAt"), CN_TZ)
          for e in (_read(wiki / "raw/atlas/nice_event_CN.json", []) or [])
          if isinstance(e, dict) and e.get("id")}
    jp = {int(e.get("id")): _date_from_ts(e.get("startedAt"), JP_TZ)
          for e in (_read(wiki / "raw/atlas/nice_event_JP.json", []) or [])
          if isinstance(e, dict) and e.get("id")}
    pairs = []
    for eid, cd in cn.items():
        jd = jp.get(eid)
        if not cd or not jd:
            continue
        lag = (cd - jd).days
        if 200 <= lag <= 600:
            pairs.append((cd, lag))
    pairs.sort()
    return pairs


def _estimate_lag(cn_day: dt.date, pairs) -> int:
    """按 CN 日期附近同类活动档期差的中位数回推日服日期。"""
    nearby = [lag for day, lag in pairs if abs((day - cn_day).days) <= 550]
    if len(nearby) >= 3:
        nearby.sort()
        lag = nearby[len(nearby) // 2]
        return max(300, min(450, int(lag)))
    # 缺少活动样本时按服务器大致档期（开服 14 个月，之后约 1 年）回推
    if cn_day.year <= 2017:
        return 426
    if cn_day.year == 2018:
        return 390
    if cn_day.year == 2019:
        return 375
    return 365


def _name_matches(sid: str, name: str, named, cn_day: dt.date | None,
                  pairs) -> dt.date | None:
    key = _norm_name(name)
    if not key:
        return None
    candidates = [day for gname, day in named if key in gname]
    if not candidates:
        return None
    if cn_day is not None:
        lag = _estimate_lag(cn_day, pairs)
        expected = cn_day - dt.timedelta(days=lag)
        # 仅接受落在「国服日期之前约 1 年」窗口内的同名卡池，避免把复刻当首发
        lo = cn_day - dt.timedelta(days=min(lag + 170, 600))
        hi = cn_day - dt.timedelta(days=max(lag - 170, 120))
        candidates = [d for d in candidates if lo <= d <= hi]
        if not candidates:
            return None
        return min(candidates, key=lambda d: abs((d - expected).days))
    return min(candidates)


def _updated_maps(wiki: Path) -> tuple[dict, dict]:
    out = []
    for region in ("CN", "JP"):
        state = _read(wiki / f"data/servant_sync_state_{region}.json", {}) or {}
        updated = state.get("updated") if isinstance(state, dict) else None
        out.append(updated if isinstance(updated, dict) else {})
    return out[0], out[1]


def _sid_for_names(wiki: Path, region: str) -> dict[str, str]:
    return {sid: str((data or {}).get("name") or "")
            for sid, data in _iter_servants(wiki, region)}


def build(wiki=None) -> dict:
    root = _wiki(wiki)
    cno_to_sids = _cno_to_sids(root)
    cn_public = _cn_public_dates(root, cno_to_sids)
    jp_events, jp_featured, jp_named = _jp_data(root)
    overrides = _overrides(root)
    lag_pairs = _event_lag_pairs(root)
    updated_cn, updated_jp = _updated_maps(root)

    all_ids = set()
    names = {"CN": _sid_for_names(root, "CN"), "JP": _sid_for_names(root, "JP")}
    for region in ("CN", "JP"):
        all_ids.update(names[region])

    items: dict[str, dict] = {}
    for sid in sorted(all_ids, key=lambda x: (not x.isdigit(), int(x) if x.isdigit() else x)):
        ov = overrides.get(sid) if isinstance(overrides.get(sid), dict) else {}
        cn_day = _parse_date(ov.get("cn")) or cn_public.get(sid)
        jp_day = _parse_date(ov.get("jp"))
        jp_src = "override" if jp_day else ""
        jp_est = False

        # 国服开服即实装 → 日服也一定是开服批次
        if cn_day and cn_day == _parse_date(CN_LAUNCH):
            if not jp_day:
                jp_day = _parse_date(JP_LAUNCH)
                jp_src = "launch"
        # 日服没有明确来源：活动赠送 → 日服同名卡池 → 国服归档回推
        if not jp_day and sid in jp_events:
            jp_day = jp_events[sid]
            jp_src = "event"
        if not jp_day and sid in names["JP"]:
            day = _name_matches(sid, names["JP"][sid], jp_named, cn_day, lag_pairs)
            if day:
                jp_day = day
                jp_src = "gacha_name"
        if not jp_day and sid in jp_featured:
            fd = jp_featured[sid]
            if cn_day is None:
                jp_day = fd
                jp_src = "gacha_feature"
            else:
                # 有国服日期时只接受符合档期差的首次 UP，过滤复刻
                lag = _estimate_lag(cn_day, lag_pairs)
                if (cn_day - fd).days >= 120 and (cn_day - fd).days <= 600:
                    jp_day = fd
                    jp_src = "gacha_feature"
        if not jp_day and cn_day is not None:
            jp_day = cn_day - dt.timedelta(days=_estimate_lag(cn_day, lag_pairs))
            jp_src = "estimated_from_cn"
            jp_est = True

        # 最近更新时间 = CN/JP raw 最后一次变化的较大值
        times = []
        for updated, region in ((updated_cn, "CN"), (updated_jp, "JP")):
            if sid in updated:
                d = _parse_date(updated.get(sid))
                if d:
                    times.append(d)
        updated_day = max(times) if times else None

        if not cn_day and not jp_day and not updated_day:
            continue
        items[sid] = {
            "cn_release_at": cn_day.isoformat() if cn_day else "",
            "jp_release_at": jp_day.isoformat() if jp_day else "",
            "jp_release_estimated": bool(jp_est),
            "updated_at": updated_day.isoformat() if updated_day else "",
            "cn_source": str(ov.get("cn_source") or ("public" if cn_day and not ov.get("cn") else "override" if ov.get("cn") else "")),
            "jp_source": jp_src,
        }

    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": dt.datetime.now(CN_TZ).isoformat(timespec="seconds"),
        "desc": "从者国服/日服实装日期（首次可获得）与 wiki 资料最近更新时间",
        "source": SOURCE,
        "count": len(items),
        "items": items,
    }


def load(wiki=None) -> dict:
    path = _wiki(wiki) / "data/servant_dates.json"
    data = _read(path, {}) or {}
    items = data.get("items") if isinstance(data, dict) else None
    return items if isinstance(items, dict) else {}


def write(wiki=None) -> int:
    root = _wiki(wiki)
    payload = build(root)
    path = root / "data/servant_dates.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)
    # 登记到 artifacts_meta（gen_machine_data 后续会保留其它条目）
    meta_path = root / "data" / "artifacts_meta.json"
    meta = _read(meta_path, {}) or {}
    artifacts = meta.get("artifacts") if isinstance(meta, dict) else None
    if not isinstance(artifacts, dict):
        artifacts = {}
    artifacts["servant_dates.json"] = {
        "count": payload["count"],
        "generated_at": payload["generated_at"],
    }
    meta.update({"schema_version": meta.get("schema_version") or 1, "artifacts": artifacts})
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return payload["count"]


def main() -> int:
    count = write()
    print(f"✓ servant_dates: {count} 位")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
