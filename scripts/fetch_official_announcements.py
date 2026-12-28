#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""官网公告 → data/official_announcements.json（活动/维护/卡池，最近一年）。

数据源：B 站 FGO 官网公告（api.biligame.com，唯一来源）。
产物：
    <wiki>/data/official_announcements.json
    {"schema_version":1,"built_at":"YYYY-MM-DD","source":"official",
     "events":[...],"gacha":[...]}

规则（详见 rules/official_announcements.md）：
- 活动/卡池只认官网公告，不用 Atlas/Mooncell 的预估/日服数据；
- 标题只做排版清洗（去【限时】/外层引号/结尾感叹号等），不改文字；raw_title 留档；
- 官网没写日期就留空，不推算；
- 说明/福利/兑换券类公告不收录；PV/预告/「维护后开幕」不归活动或维护；
- 维护公告以 kind=maint 收进 events；FGOUID 的维护订阅推送另走自己的扫描，不读这份数据；
- 与已有文件合并保留最近一年：当前列表里的旧误分类会被移除，已从列表消失但仍在
  一年内的旧档继续保留；没有变化时不重写文件（避免每天制造无意义提交）。

用法：
    python3 scripts/fetch_official_announcements.py              # 抓官网 + 清洗 + 写入
    python3 scripts/fetch_official_announcements.py --dry-run    # 只抓取并打印统计，不写
    python3 scripts/fetch_official_announcements.py --check      # 只校验现有契约，不联网
"""
from __future__ import annotations

import argparse
import json
import os
import re
import time
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

WIKI = Path(os.environ.get("FGO_WIKI", str(Path.home() / "fgo-wiki"))).expanduser()
DATA_DIR = WIKI / "data"
OUT = DATA_DIR / "official_announcements.json"
META = DATA_DIR / "artifacts_meta.json"

API = ("https://api.biligame.com/news/list.action?gameExtensionId=45"
       "&positionId=2&pageNum={page}&pageSize=50&typeId=")
DETAIL_API = "https://api.biligame.com/news/{id}"
UA = {"User-Agent": "Mozilla/5.0 (compatible; fgo-wiki/1.0)"}
KEEP_DAYS = 365
SCHEMA_VERSION = 1
REQUIRED_TOP = ("schema_version", "built_at", "source", "events", "gacha")

# ---------------------------------------------------------------- 分类（官网列表标题）
KIND_RULES = (
    ("召唤", ("推荐召唤", "召唤")),
    ("活动", ("【限时】", "活动", "纪念")),
)


def _is_maint_notice(title: str) -> bool:
    """只有真正的维护公告才归维护；「维护后开幕」这类 PV/预告不算。"""
    t = title or ""
    if any(k in t for k in ("维护公告", "停机维护", "维护通知", "停机公告", "维护时间")):
        return True
    if any(k in t for k in ("维护后", "维护前")):
        return False
    return "维护" in t or "停机" in t


def classify_news(title: str) -> str:
    """列表标题 → 原始类型（维护 / 活动 / 召唤 / 公告）。"""
    if _is_maint_notice(title):
        return "维护"
    for kind, keys in KIND_RULES:
        if any(k in (title or "") for k in keys):
            return kind
    return "公告"


# ---------------------------------------------------------------- 清洗 / 收录规则
_TAG_RE = re.compile(r"^\s*(?:【[^】]{1,12}】\s*)+")
_QUOTE_PAIRS = (("『", "』"), ("「", "」"), ("“", "”"), ("《", "》"))
_TRAIL_RE = re.compile(r"[\s！!。．.、，,；;：:]+$")
_OPENING_RE = re.compile(r"(?:开幕|开启|开放|登场)")
_PREVIEW_RE = re.compile(r"(?:PV|预告|公开中|维护后|维护前)", re.I)


def clean_title(raw: str) -> str:
    """只去排版符号，不改文字。"""
    t = (raw or "").strip()
    t = _TAG_RE.sub("", t)
    t = _TRAIL_RE.sub("", t)
    m = re.match(r"^『(.+)』(举办|开放|开启|登场)?$", t)
    if m:
        t = m.group(1).strip() + (m.group(2) or "")
    for left, right in _QUOTE_PAIRS:
        if t.startswith(left) and t.endswith(right) and len(t) > 2:
            t = t[1:-1].strip()
            break
    t = _TRAIL_RE.sub("", t)
    return re.sub(r"\s+", " ", t).strip()


def is_explainer(title: str) -> bool:
    """「介绍Saber职阶的推荐召唤内容！」这类说明公告，不是卡池。"""
    t = title or ""
    return ("介绍" in t) and ("召唤" in t) and ("内容" in t or "详情" in t)


def is_opening_announcement(title: str) -> bool:
    """正式的开章节/活动开幕公告（不是 PV/预告，也不是维护时刻）。"""
    t = title or ""
    if _PREVIEW_RE.search(t):
        return False
    return bool(_OPENING_RE.search(t))


def is_non_event(title: str) -> bool:
    """福利/兑换/补偿类公告，不是活动。"""
    t = title or ""
    if "赠送" in t and "礼装" in t:
        return True
    if any(k in t for k in ("兑换券", "交换获得", "礼包", "补偿")):
        return True
    return False


def classify(raw_kind: str, title: str) -> str | None:
    """返回 event / gacha / maint / None（不收录）。"""
    if is_explainer(title):
        return None
    # 官网列表有时把正式开幕公告标成「公告」（如「第2部 终章」开幕）：
    # 只要标题不是 PV/预告/维护后，且带开幕/开启语义，就按活动收录。
    if raw_kind in ("公告", "维护", "maint") and is_opening_announcement(title):
        return None if is_non_event(title) else "event"
    if raw_kind == "维护":
        if ("维护后" in title or "维护前" in title) and "维护公告" not in title and "停机" not in title:
            return None
        return "maint"
    if raw_kind == "maint":
        return "maint"
    if raw_kind == "公告":
        return None
    if raw_kind == "召唤":
        return "gacha"
    if raw_kind == "活动":
        return None if is_non_event(title) else "event"
    return None


def to_record(row: dict) -> dict | None:
    """news 行 → 统一公告记录；不收录返回 None。"""
    raw_title = (row.get("title") or "").strip()
    kind = classify((row.get("kind") or "").strip(), raw_title)
    if not kind:
        return None
    return {
        "id": str(row.get("id") or ""),
        "kind": kind,
        "title": clean_title(raw_title),
        "raw_title": raw_title,
        "start_at": (row.get("start_at") or "")[:10],
        "end_at": (row.get("end_at") or "")[:10],
        "detail_url": "",
        "banner_url": (row.get("img_url") or "").strip(),
        "source": "official",
    }


def within_year(row: dict, today: date | None = None) -> bool:
    """只保留最近一年：优先看结束时间，其次开始时间，再其次公告时间。"""
    today = today or date.today()
    cutoff = today - timedelta(days=KEEP_DAYS)
    for key in ("end_at", "start_at"):
        v = (row.get(key) or "")[:10]
        if v:
            try:
                return date.fromisoformat(v) >= cutoff
            except ValueError:
                continue
    v = (row.get("ctime") or "")[:10]
    try:
        return date.fromisoformat(v) >= cutoff
    except ValueError:
        return False


def split_records(rows: list[dict], today: date | None = None) -> dict[str, list[dict]]:
    """把 news 行拆成 events / gacha，按 (kind, id) 去重。"""
    out = {"events": [], "gacha": []}
    seen: set[tuple[str, str]] = set()
    for row in rows:
        if not within_year(row, today):
            continue
        rec = to_record(row)
        if not rec or not rec["id"]:
            continue
        key = (rec["kind"], rec["id"])
        if key in seen:
            continue
        seen.add(key)
        if rec["kind"] == "gacha":
            out["gacha"].append(rec)
        else:
            out["events"].append(rec)
    for v in out.values():
        v.sort(key=lambda r: (r["start_at"] or "9999-12-31", r["id"]))
    return out


def merge_records(old: dict, data: dict, current_ids: set[str]) -> dict[str, dict]:
    """合并新数据与旧归档。

    旧归档里仍在本次列表 ID 集合中的条目，如果本次分类不再收录（如旧版误收的
    PV/维护预告），随本次导出移除；已从列表消失、不在 current_ids 里的旧条目
    继续保留，用来凑满一年历史数据。
    """
    merged: dict[str, dict] = {"events": {}, "gacha": {}}
    for key in ("events", "gacha"):
        for r in old.get(key) or []:
            rid = str(r.get("id") or "")
            if rid and rid not in current_ids:
                merged[key][rid] = r
        for r in data.get(key) or []:
            rid = str(r.get("id") or "")
            if rid:
                merged[key][rid] = r
    return merged


# ---------------------------------------------------------------- 正文日期解析
_DATE = re.compile(r"(\d{4})年(\d{1,2})月(\d{1,2})日(?:（[^）]*）)?")
_MD = re.compile(r"(\d{1,2})月(\d{1,2})日(?:（[^）]*）)?")
_SPAN = re.compile(r"(?:时间|举办期间|活动期间)[：:]\s*([^\n。；;]{0,120})")
DATE_RANGE = re.compile(
    r"(\d{4})年(\d{1,2})月(\d{1,2})日\s*(?:（[^）]*）)?\s*"
    r"(?:(维护后)|(\d{1,2})[:：](\d{2}))?\s*"
    r"(?:[~～\-—ー至]|〜)\s*"
    r"(?:前\s*)?(?:(\d{4})年)?(\d{1,2})月(\d{1,2})日\s*(?:（[^）]*）)?\s*"
    r"(?:(\d{1,2})[:：](\d{2}))?"
)
_BLOCK_HDR = re.compile(r"[◆◇]\s*([^◆◇\n]{0,24})\s*[◆◇]|^(\S[^\n]{0,18})[：:]?$", re.M)
_SKIP_LABEL = ("领取", "交换", "报名", "预约", "兑换", "补发", "发放", "购买", "领取期限")


def _mk_date(y: int, m: int, d: int) -> str:
    try:
        return date(int(y), int(m), int(d)).isoformat()
    except ValueError:
        return ""


def _strip_html(text: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", text or "")
    text = re.sub(r"<[^>]+>", "", text).replace("&nbsp;", " ")
    return text


def parse_schedule(text: str) -> list[dict]:
    """把正文里的「时间：A ~ B」全部抠出来，返回 [{label, start, end}]。"""
    out = []
    for m in DATE_RANGE.finditer(text or ""):
        y, mo, d, aft, sh, sm, y2, mo2, d2, eh, em = m.groups()
        start = f"{int(y):04d}-{int(mo):02d}-{int(d):02d}"
        if sh:
            start += f" {int(sh):02d}:{sm}"
        end = f"{int(y2 or y):04d}-{int(mo2):02d}-{int(d2):02d}"
        if eh:
            end += f" {int(eh):02d}:{em}"
        before = (text or "")[max(0, m.start() - 120):m.start()]
        label = ""
        for mm in _BLOCK_HDR.finditer(before):
            cand = (mm.group(1) or mm.group(2) or "").strip()
            if 0 < len(cand) <= 24:
                label = cand
        out.append({"label": label, "start": start, "end": end, "maintain": bool(aft)})
    return out


def pick_main_range(items: list[dict]) -> dict | None:
    """挑主时段：优先「活动时间/举办期间」，跳过领取/交换之类。"""
    if not items:
        return None
    good = [x for x in items if not any(k in x["label"] for k in _SKIP_LABEL)]
    pool = good or items
    for key in ("活动时间", "举办期间", "实施期间", "时间"):
        for x in pool:
            if key in x["label"]:
                return x
    return pool[0]


def parse_span(text: str, ctime: str) -> tuple[str, str]:
    """从正文里抠出活动起止日期（只到天，够日历用）。"""
    flat = re.sub(r"\s+", " ", _strip_html(text)).strip()
    m = _SPAN.search(flat)
    seg = m.group(1) if m else flat[:200]

    def _year(v: str) -> int:
        digits = "".join(ch for ch in str(v or "") if ch.isdigit())
        return int(digits[:4]) if len(digits) >= 4 else 0

    years = {y for y in (_year(x.group(1)) for x in _DATE.finditer(flat)) if y}
    base_year = min(years) if years else (_year((ctime or "")[:4]) or datetime.now().year)
    full = [x for x in _DATE.finditer(seg)]
    if len(full) >= 2:
        a, b = full[0], full[1]
        return _mk_date(a.group(1), a.group(2), a.group(3)), _mk_date(b.group(1), b.group(2), b.group(3))
    if len(full) == 1:
        a = full[0]
        start = _mk_date(a.group(1), a.group(2), a.group(3))
        md = [x for x in _MD.finditer(seg[a.end():])]
        if md:
            return start, _mk_date(a.group(1), md[0].group(1), md[0].group(2))
        return start, ""
    md = list(_MD.finditer(seg))
    if len(md) >= 2:
        return (_mk_date(base_year, md[0].group(1), md[0].group(2)),
                _mk_date(base_year, md[1].group(1), md[1].group(2)))
    any_full = list(_DATE.finditer(flat))
    if any_full:
        a = any_full[0]
        return _mk_date(a.group(1), a.group(2), a.group(3)), ""
    return "", ""


# ---------------------------------------------------------------- 抓取
def _get_json(url: str, timeout: int = 20):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def fetch_list(pages: int = 12, timeout: int = 20, retries: int = 2) -> list[dict]:
    """抓最近几页官网公告列表（每页 50 条）。整页失败重试后跳过后续页。"""
    out: list[dict] = []
    for page in range(1, pages + 1):
        data = None
        for attempt in range(retries + 1):
            try:
                data = _get_json(API.format(page=page), timeout)
                break
            except Exception as e:  # noqa: BLE001
                if attempt >= retries:
                    print(f"  ⚠ 列表第 {page} 页抓取失败：{type(e).__name__}: {e}")
                else:
                    time.sleep(2)
        if not data:
            break
        items = data.get("data") or []
        if not items:
            break
        out.extend(items)
    return out


def fetch_detail(nid: str, timeout: int = 20) -> str:
    """公告详情 HTML；失败返回空串（保留列表里已有的日期/标题）。"""
    try:
        req = urllib.request.Request(DETAIL_API.format(id=nid), headers=UA)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.load(r)
        return ((data.get("data") or {}).get("content") or "")
    except Exception:  # noqa: BLE001
        return ""


def _first_banner(html: str) -> str:
    for u in re.findall(r'<img[^>]+src=["\']([^"\']+)["\']', html or ""):
        if u.startswith("//"):
            u = "https:" + u
        if u.startswith("http") and "hdslb" in u:
            return u
    return ""


def _old_by_id(old: dict) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for key in ("events", "gacha"):
        for rec in old.get(key) or []:
            if isinstance(rec, dict) and rec.get("id"):
                out[str(rec["id"])] = rec
    return out


def build_rows(items: list[dict], old: dict | None = None, *,
               detail_fetcher=None, sleep: float = 0.8,
               today: date | None = None) -> list[dict]:
    """列表项 → 清洗前的 news 行（id/title/kind/ctime/start_at/end_at/img_url）。

    已有归档的条目先复用旧日期/横幅，缺日期或横幅且仍未过保留期的才补抓详情页。
    """
    detail_fetcher = detail_fetcher or fetch_detail
    old_recs = _old_by_id(old or {})
    today = today or date.today()
    rows: list[dict] = []
    for item in items:
        title = (item.get("title") or "").strip()
        rid = str(item.get("id") or "")
        if not rid or not title:
            continue
        ctime = (item.get("ctime") or "").strip()
        body = item.get("content") or ""
        raw_kind = classify_news(title)
        sched = pick_main_range(parse_schedule(body))
        if sched:
            start, end = sched["start"], sched["end"]
        else:
            start, end = parse_span(body, ctime)
        if not start:
            m = _DATE.search(title)
            if m:
                start = _mk_date(m.group(1), m.group(2), m.group(3))
        prev = old_recs.get(rid) or {}
        start = start or (prev.get("start_at") or "")
        end = end or (prev.get("end_at") or "")
        row = {
            "id": rid,
            "title": title,
            "kind": raw_kind,
            "ctime": ctime,
            "start_at": start,
            "end_at": end,
            "img_url": (prev.get("banner_url") or "").strip(),
        }
        # 不收录的说明/福利/预告公告不必补抓详情页
        if not classify(raw_kind, title):
            rows.append(row)
            continue
        if within_year(row, today) and (not row["start_at"] or not row["img_url"]):
            html = detail_fetcher(rid)
            if html:
                plain = _strip_html(html)
                sched = pick_main_range(parse_schedule(plain))
                if sched:
                    row["start_at"], row["end_at"] = sched["start"], sched["end"]
                elif not row["start_at"]:
                    st, en = parse_span(plain, ctime)
                    row["start_at"], row["end_at"] = st or row["start_at"], en or row["end_at"]
                if not row["img_url"]:
                    row["img_url"] = _first_banner(html)
                if sleep:
                    time.sleep(sleep)
        rows.append(row)
    return rows


# ---------------------------------------------------------------- 产物
def _sort_key(r: dict):
    return (r.get("start_at") or "9999-12-31", r.get("id") or "")


def build_payload(rows: list[dict], old: dict | None = None,
                  current_ids: set[str] | None = None,
                  today: date | None = None) -> dict:
    today = today or date.today()
    old = old or {}
    data = split_records(rows, today)
    if current_ids is None:
        current_ids = {str(r.get("id")) for r in rows if r.get("id")}
    merged = merge_records(old, data, current_ids)
    for key in ("events", "gacha"):
        merged[key] = [r for r in merged[key].values() if within_year(r, today)]
        merged[key].sort(key=_sort_key)
    return {
        "schema_version": SCHEMA_VERSION,
        "built_at": today.isoformat(),
        "source": "official",
        "events": merged["events"],
        "gacha": merged["gacha"],
    }


def _canon(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def payload_equal(old: dict, new: dict) -> bool:
    """数据体没变（只有 built_at 不同不算变），用于避免无意义重写/提交。"""
    for key in ("schema_version", "source", "events", "gacha"):
        if _canon(old.get(key)) != _canon(new.get(key)):
            return False
    return True


def validate_payload(payload: dict) -> list[str]:
    """校验契约结构（不联网、不校验数据新旧）。"""
    errs: list[str] = []
    if not isinstance(payload, dict):
        return ["顶层不是对象"]
    for key in REQUIRED_TOP:
        if key not in payload:
            errs.append(f"缺少顶层字段 {key}")
    if payload.get("schema_version") != SCHEMA_VERSION:
        errs.append(f"schema_version 应为 {SCHEMA_VERSION}，实际 {payload.get('schema_version')!r}")
    if payload.get("source") != "official":
        errs.append(f"source 应为 official，实际 {payload.get('source')!r}")
    for key in ("events", "gacha"):
        items = payload.get(key)
        if not isinstance(items, list):
            errs.append(f"{key} 不是数组")
            continue
        seen: set[str] = set()
        for i, r in enumerate(items):
            if not isinstance(r, dict):
                errs.append(f"{key}[{i}] 不是对象")
                continue
            if not r.get("id"):
                errs.append(f"{key}[{i}] 缺少 id")
            elif str(r["id"]) in seen:
                errs.append(f"{key} 重复 id：{r['id']}")
            else:
                seen.add(str(r["id"]))
            if not r.get("title"):
                errs.append(f"{key}[{i}] 缺少 title")
            for f in ("raw_title", "start_at", "end_at", "banner_url"):
                if f not in r:
                    errs.append(f"{key}[{i}] 缺少 {f}")
            if key == "events":
                if r.get("kind") not in ("event", "maint"):
                    errs.append(f"events[{i}] kind 非法：{r.get('kind')!r}")
    return errs


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def _write_meta(payload: dict) -> None:
    meta: dict = {}
    try:
        meta = json.loads(META.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        meta = {"schema_version": SCHEMA_VERSION, "artifacts": {}}
    if not isinstance(meta, dict):
        meta = {"schema_version": SCHEMA_VERSION, "artifacts": {}}
    artifacts = meta.setdefault("artifacts", {})
    if not isinstance(artifacts, dict):
        artifacts = meta["artifacts"] = {}
    events, gacha = payload.get("events") or [], payload.get("gacha") or []
    artifacts["official_announcements.json"] = {
        "count": len(events) + len(gacha),
        "counts": {"events": len(events), "gacha": len(gacha)},
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }
    meta["generated_at"] = datetime.now().isoformat(timespec="seconds")
    _atomic_write_json(META, meta)


def _load_old() -> dict:
    if not OUT.is_file():
        return {}
    try:
        data = json.loads(OUT.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception as e:  # noqa: BLE001
        print(f"  ⚠ 现有 {OUT.name} 读取失败（{e}），按空归档处理")
        return {}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=12)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--check", action="store_true", help="只校验现有契约，不联网")
    ap.add_argument("--no-details", action="store_true", help="不补抓详情页（调试用）")
    args = ap.parse_args(argv)

    if args.check:
        payload = _load_old()
        errs = validate_payload(payload)
        if errs:
            print("✗ official_announcements.json 契约校验失败：")
            for e in errs[:20]:
                print("  !", e)
            return 1
        print(f"✓ official_announcements: events={len(payload['events'])} "
              f"gacha={len(payload['gacha'])} built_at={payload.get('built_at')}")
        return 0

    old = _load_old()
    print(f"抓取官网公告（pages={args.pages}）…")
    items = fetch_list(args.pages)
    if not items:
        print("✗ 官网公告列表为空（网络/接口异常），保留旧文件")
        return 1
    today = date.today()
    rows = build_rows(
        items, old,
        detail_fetcher=(lambda _id: "") if args.no_details else None,
        today=today,
    )
    payload = build_payload(
        rows, old,
        current_ids={str(i.get("id")) for i in items if i.get("id")},
        today=today,
    )
    print(f"公告行 {len(rows)} → 活动/维护 {len(payload['events'])} / 卡池 {len(payload['gacha'])}")
    errs = validate_payload(payload)
    if errs:
        print("✗ 契约校验失败（保留旧文件）：")
        for e in errs[:20]:
            print("  !", e)
        return 1
    if args.dry_run:
        for r in payload["events"][:5]:
            print("  E", r["id"], r["kind"], r["title"], r["start_at"], r["end_at"])
        for r in payload["gacha"][:5]:
            print("  G", r["id"], r["title"], r["start_at"], r["end_at"])
        return 0
    if old and payload_equal(old, payload):
        print("官网公告无变化，保留现有文件")
        return 0
    _atomic_write_json(OUT, payload)
    _write_meta(payload)
    print(f"→ {OUT.relative_to(WIKI)}")
    print("→ data/artifacts_meta.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
