#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""FGOUID 数据库契约（阶段 A）：召唤台词 / 羁绊加成礼装 / 羁绊礼装反查 / 旧活动卡池表。

产物（data/）：
  voices.json       从者召唤台词（CN 优先，JP 只补国服没有的从者）
  bond_bonus.json   羁绊加成礼装条件与达标名单（FGOUID 本地补图鉴/礼装 id）
  bondce.json       从者 → 羁绊加成礼装反查（供 FGOUID card/bondce.json）
  events_gacha.json 旧 events / gacha 表（含 raw 回填的 banner / UP）

阶段 A 目标：FGOUID 不再读 wiki raw/servants、raw/gacha、raw/events、
entities/bond-ce 或 card-render 代码；基础从者/礼装/御主礼装 MD 仍在阶段 B 收口。
"""
from __future__ import annotations

import datetime
import json
import os
import re
from pathlib import Path

WIKI = Path(os.environ.get("FGO_WIKI", "~/fgo-wiki")).expanduser()
DATA_DIR = WIKI / "data"
META = DATA_DIR / "artifacts_meta.json"
SCHEMA_VERSION = 1

DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
HEAD = re.compile(r"^# 羁绊礼装：No\.(\d+)\s+(.+)$")
CLS_SEC = re.compile(r"^###\s+(.+?)（(\d+)）\s*$")
SVT_LINE = re.compile(r"^- (★+)\s+(.+?)\(#(\d+)\)\s*(\*)?\s*(\[[^]]*\])?\s*$")
_TERM = re.compile(r"〔([^〕]+)〕")
_STAGE = re.compile(r"〔仅[^〕]*〕")
_PLACEHOLDER = re.compile(r"[（(][^）)]*(待[^）)]*补充|模拟器补充|共\s*0\s*骑)[^）)]*[）)]|共\s*0\s*骑")
CLEAN_VOICE = [
    (re.compile(r"\[ruby=[^\]]*\](.*?)\[/ruby\]"), r"\1"),
    (re.compile(r"\[r\]"), "\n"),
    (re.compile(r"\[k\]"), ""),
    (re.compile(r"\[[a-zA-Z]+(?:=[^\]]*)?\]"), ""),
]


def _now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("\n", " ")).strip()


def _clean_up(text: str) -> str:
    text = _PLACEHOLDER.sub("", text or "")
    text = re.sub(r"\s*/\s*(?=/)|^\s*/\s*|\s*/\s*$", "", text)
    return re.sub(r"\s+", " ", text).strip(" /")


def _norm_date(v: str) -> str:
    m = DATE_RE.search(v or "")
    return m.group(0) if m else ""


def _clean_voice(text: str) -> str:
    t = str(text or "").strip()
    for pat, rep in CLEAN_VOICE:
        t = pat.sub(rep, t)
    t = t.replace("\r", "").strip()
    return re.sub(r"\n{2,}", "\n", t).strip()


def _write(name: str, payload: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = DATA_DIR / (name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, DATA_DIR / name)
    try:
        meta = json.loads(META.read_text(encoding="utf-8"))
    except Exception:
        meta = {"schema_version": 1, "artifacts": {}}
    meta.setdefault("artifacts", {})[name] = {
        "count": payload.get("count", 0),
        "counts": payload.get("counts") or {},
        "generated_at": payload.get("generated_at"),
    }
    meta["generated_at"] = payload.get("generated_at")
    tmp = META.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, META)
    print(f"  → data/{name} (count={payload.get('count', 0)})")


# ---------------- 召唤台词 ----------------
def build_voices(wiki: Path = WIKI) -> dict:
    raw = wiki / "raw" / "servants"
    rows: dict[str, str] = {}
    cn_ids = {p.stem for p in (raw / "CN").glob("*.json")} if (raw / "CN").is_dir() else set()
    for region in ("CN", "JP"):
        d = raw / region
        if not d.is_dir():
            continue
        for fp in sorted(d.glob("*.json")):
            sid = fp.stem
            if sid in rows or (region == "JP" and sid in cn_ids):
                continue
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
            except Exception:
                continue
            text = ""
            for grp in (data.get("profile") or {}).get("voices") or []:
                for ln in grp.get("voiceLines") or []:
                    if ln.get("condType") != "svtGet":
                        continue
                    vals = ln.get("text") or []
                    if vals:
                        text = _clean_voice(vals[0])
                        break
                if text:
                    break
            if text:
                rows[sid] = text
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": ["raw/servants/{CN,JP}"],
        "count": len(rows),
        "items": rows,
    }


# ---------------- 羁绊加成礼装 ----------------
def build_bond_bonus(wiki: Path = WIKI) -> dict:
    d = wiki / "entities" / "bond-ce"
    items = []
    for fp in sorted(d.glob("羁绊礼装：No.*.md")):
        text = fp.read_text(encoding="utf-8")
        lines = text.splitlines()
        m = HEAD.match(lines[0].strip()) if lines else None
        if not m:
            continue
        no, name = m.group(1), m.group(2).strip()
        server = "日服" if "**服务器**: 日服" in text else "国服"
        cond = ""
        mc = re.search(r"\*\*加成对象条件\*\*:\s*(.+)", text)
        if mc:
            cond = mc.group(1).strip()
        base = mx = ""
        mb = re.findall(r"\*\*加成倍率\*\*:\s*(\d+)%", text)
        if len(mb) >= 2:
            base, mx = mb[0] + "%", mb[1] + "%"
        elif mb:
            base = mx = mb[0] + "%"
        svts = []
        cur_cls = ""
        for line in lines:
            cs = CLS_SEC.match(line.rstrip())
            if cs:
                cur_cls = cs.group(1).strip()
                continue
            sm = SVT_LINE.match(line.rstrip())
            if sm and cur_cls:
                svts.append({
                    "cno": int(sm.group(3)),
                    "name": sm.group(2).strip(),
                    "cls": cur_cls,
                    "rarity": len(sm.group(1)),
                    "jp": 1 if sm.group(4) else 0,
                })
        items.append({
            "ce_no": no, "name": name, "cond": cond, "base": base, "mx": mx,
            "server": server, "cls_only": "", "ce_id": "", "svts": svts,
        })

    # 按职阶限定的羁绊加成礼装（wiki 索引刻意没收录，因为职阶本身就是检索维度）
    extra = (
        ("2124", "手稿之翼", "9408060", "魔术师", "国服"),
        ("2142", "秘密任务", "9408220", "骑兵", "国服"),
        ("2607", "流転の剣聖", "9409320", "剑士", "日服"),
    )
    for no, name, ce_id, cls, server in extra:
        if not any(c["ce_no"] == no for c in items):
            items.append({
                "ce_no": no, "name": name, "cond": f"〔{cls}〕", "base": "4%",
                "mx": "20%", "server": server, "cls_only": cls, "ce_id": ce_id,
                "svts": [],
            })
        else:
            for c in items:
                if c["ce_no"] == no:
                    c["cls_only"] = cls
                    c["ce_id"] = c["ce_id"] or ce_id
    total_svts = sum(len(x["svts"]) for x in items)
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": ["entities/bond-ce"],
        "count": len(items),
        "counts": {"ces": len(items), "svts": total_svts},
        "items": items,
    }


# ---------------- 羁绊礼装反查（供 FGOUID card/bondce.json） ----------------
def _cond_terms(cond: str) -> list[str]:
    return _TERM.findall(_STAGE.sub("", cond or ""))


def _short_label(cond: str) -> str:
    return "・".join(_cond_terms(cond)) or cond


def build_bondce(wiki: Path = WIKI) -> dict:
    d = wiki / "entities" / "bond-ce"
    names: dict[str, str] = {}
    idx = d / "index.md"
    if idx.is_file():
        for line in idx.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\|\s*(No\.\d+)\s*\|\s*\[([^\]]+)\]", line)
            if m:
                names[m.group(1)] = m.group(2)
    out: dict[str, list[dict]] = {}
    rev = d / "从者适配反查.md"
    if rev.is_file():
        for line in rev.read_text(encoding="utf-8").splitlines():
            m = re.search(r"\(#(\d+)\)", line)
            if not m:
                continue
            cell = line.rsplit("|", 2)[1]
            rows = []
            for seg in cell.split("；"):
                seg = seg.strip()
                if not seg:
                    continue
                no_m = re.search(r"(No\.\d+)", seg)
                b_m = re.search(r"(\+\d+%)", seg)
                cond = re.sub(r"\s*\+\d+%（No\.\d+）", "", seg).strip("（） ")
                cond = cond.strip("（）")
                if not no_m:
                    continue
                rows.append({
                    "no": no_m.group(1),
                    "name": names.get(no_m.group(1), ""),
                    "cond": cond,
                    "short": _short_label(cond),
                    "bonus": b_m.group(1) if b_m else "",
                })
            if rows:
                out[m.group(1)] = rows
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": ["entities/bond-ce/从者适配反查.md", "entities/bond-ce/index.md"],
        "count": len(out),
        "items": out,
    }


# ---------------- 旧 events / gacha 表 ----------------
def _parse_sections(text: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    cur = None
    for line in text.splitlines():
        if line.startswith("## "):
            cur = line[3:].strip()
            out.setdefault(cur, [])
        elif line.startswith("### "):
            cur = line[4:].strip()
            out.setdefault(cur, [])
        elif cur:
            out[cur].append(line)
    return out


def _parse_table(lines: list[str]) -> dict[str, str]:
    kv: dict[str, str] = {}
    for line in lines:
        m = re.match(r"^\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*$", line)
        if not m:
            continue
        k, v = _clean(m.group(1)), _clean(m.group(2))
        if not k or not v or v == "值" or set(k) <= set("-: "):
            continue
        kv[k] = v
    return kv


def _load_servant_names(wiki: Path) -> tuple[dict[str, str], dict[str, str]]:
    """返回 (cno→sid, sid→名称)；名称取 CN/CN_TL/JP 投影。"""
    cno2sid: dict[str, str] = {}
    try:
        cno = json.loads((wiki / "data" / "servant_cno.json").read_text(encoding="utf-8"))
        for sid, val in (cno.get("items") or {}).items():
            cno2sid[str(val)] = str(sid)
    except Exception:
        pass
    names: dict[str, str] = {}
    try:
        cards = json.loads((wiki / "data" / "servant_cards.json").read_text(encoding="utf-8"))
        for sid, it in (cards.get("items") or {}).items():
            regs = it.get("regions") or {}
            model = regs.get("CN") or regs.get("CN_TL") or regs.get("JP") or {}
            if model.get("name"):
                names[str(sid)] = str(model["name"])
    except Exception:
        pass
    return cno2sid, names


def build_events_gacha(wiki: Path = WIKI) -> dict:
    events: list[dict] = []
    gacha: list[dict] = []
    # 1) entities/events 与 entities/gacha（canonical MD）
    for f in sorted((wiki / "entities" / "events").glob("*.md")):
        if f.stem == "index":
            continue
        text = f.read_text(encoding="utf-8", errors="ignore")
        eid = f.stem
        title = text.splitlines()[0].lstrip("# ").strip()
        cn_name, _, jp_name = title.partition("｜")
        cn_name, jp_name = cn_name.strip(), (jp_name or cn_name).strip()
        base = {}
        for line in text.splitlines():
            m = re.match(r"^-\s*(.+?)[：:]\s*(.*)$", line)
            if m:
                base[m.group(1).strip()] = m.group(2).strip()
        times = {}
        m = re.search(r"## 档期\s*\n(.*?)(?=^## |\Z)", text, re.S | re.M)
        if m:
            for k in ("开始时间", "结束时间"):
                mm = re.search(rf"\|\s*{k}\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|", m.group(1))
                if mm:
                    times[k] = (mm.group(1).strip(), mm.group(2).strip())
        im = re.search(r"ID\*\*:\s*(\d+)", text)
        eid = im.group(1) if im else eid
        released = "国服实装**: ✅" in text
        jp = "日文数据 | ✅" in text
        st = times.get("开始时间", ("", ""))
        et = times.get("结束时间", ("", ""))
        for rg, nm, flag in (("CN", cn_name, released), ("JP", jp_name, jp)):
            if not flag:
                continue
            events.append({
                "id": eid, "region": rg, "name": nm,
                "event_type": base.get("类型", ""),
                "start_time": _norm_date(st[0] if rg == "CN" else st[1]),
                "end_time": _norm_date(et[0] if rg == "CN" else et[1]),
                "status": "", "banner": "", "file": str(f.relative_to(wiki)),
            })

    for f in sorted((wiki / "entities" / "gacha").glob("*.md")):
        if f.stem == "index":
            continue
        text = f.read_text(encoding="utf-8", errors="ignore")
        title = next((_clean(x[2:]).strip() for x in text.splitlines()
                      if x.startswith("# ")), f.stem)
        sec = _parse_sections(text)
        times = _parse_table(sec.get("时间", []))
        meta = {}
        for line in text.splitlines():
            if line.startswith(">"):
                for part in line.lstrip("> ").split("|"):
                    if ":" in part:
                        k, _, v = part.partition(":")
                        meta[_clean(k).strip("* ")] = _clean(v).strip()
        released = "国服实装**: ✅" in text
        jp = "日文数据**: ✅" in text
        for rg, flag in (("CN", released), ("JP", jp)):
            if not flag:
                continue
            gacha.append({
                "id": meta.get("ID") or f.stem, "region": rg, "name": title,
                "gacha_type": meta.get("类型", ""), "status": meta.get("状态", ""),
                "start_time": _norm_date(times.get("开始", "")),
                "end_time": _norm_date(times.get("结束", "")),
                "up_servants": "", "up_ids": "", "banner": "",
                "file": str(f.relative_to(wiki)),
            })

    # 2) raw 回填：gacha UP/banner + events name/banner
    cno2sid, names = _load_servant_names(wiki)
    try:
        raw_gacha = json.loads((wiki / "raw" / "gacha" / "gacha_raw.json")
                               .read_text(encoding="utf-8")).get("gachas") or {}
    except Exception:
        raw_gacha = {}
    for row in gacha:
        item = raw_gacha.get(str(row["id"]))
        if not item:
            continue
        ids, up_names = [], []
        raw_ids = item.get("servant_ids") or []
        if isinstance(raw_ids, str):
            try:
                raw_ids = json.loads(raw_ids)
            except Exception:
                raw_ids = []
        for cn in raw_ids:
            sid = cno2sid.get(str(cn))
            if not sid:
                continue
            ids.append(sid)
            up_names.append(names.get(sid, str(cn)))
        row["up_servants"] = (" / ".join(up_names) if up_names
                              else _clean_up(row.get("up_servants") or ""))[:400]
        row["up_ids"] = ",".join(ids)
        if item.get("banner"):
            row["banner"] = item["banner"]

    raw_events: dict[str, dict] = {}
    for region in ("CN", "JP"):
        d = wiki / "raw" / "events" / region
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.json")):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            raw_events[f"{region}/{data.get('id')}"] = data
    for row in events:
        item = raw_events.get(f"{row['region']}/{row['id']}")
        if not item:
            continue
        raw_name = _clean(item.get("name") or "")
        if raw_name and (not row["name"] or row["name"] == row["id"] or row["name"].isdigit()):
            row["name"] = raw_name
        row["banner"] = item.get("banner") or item.get("noticeBanner") or ""

    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": ["entities/events", "entities/gacha", "raw/gacha", "raw/events"],
        "count": len(events) + len(gacha),
        "counts": {"events": len(events), "gacha": len(gacha)},
        "events": events,
        "gacha": gacha,
    }


def main() -> int:
    if not WIKI.is_dir():
        print(f"✗ wiki 不存在：{WIKI}")
        return 1
    voices = build_voices(WIKI)
    _write("voices.json", voices)
    bb = build_bond_bonus(WIKI)
    _write("bond_bonus.json", bb)
    bc = build_bondce(WIKI)
    _write("bondce.json", bc)
    eg = build_events_gacha(WIKI)
    _write("events_gacha.json", eg)
    print(f"✓ db contracts: voices={voices['count']} bond_bonus={bb['count']} "
          f"bondce={bc['count']} events={eg['counts']['events']} gacha={eg['counts']['gacha']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
