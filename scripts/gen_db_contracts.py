#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""FGOUID 数据库契约（阶段 A + B）：召唤台词 / 羁绊 / 旧活动卡池 / 基础从者 / 礼装 / 御主礼装。

产物（data/）：
  voices.json         从者召唤台词（CN 优先，JP 只补国服没有的从者）
  bond_bonus.json     羁绊加成礼装条件与达标名单（FGOUID 本地补图鉴/礼装 id）
  bondce.json         从者 → 羁绊加成礼装反查（供 FGOUID card/bondce.json）
  events_gacha.json   旧 events / gacha 表（含 raw 回填的 banner / UP）
  servants_base.json  基础从者表（canonical MD 解析 + 别名过滤后的结果）
  craft_essences.json 礼装基础表（名/类型/效果/进度）
  ce_details.json     礼装详情（立绘/效果/ATK/HP/获取途径/解说）
  mystic_codes.json   御主礼装（MD 技能表 + raw 图标/立绘/解说）
  alias_exceptions.json 别名清理例外（wiki overrides/alias_exceptions.json）

目标：FGOUID 构建期只读 wiki `data/*.json` 契约，不再直读 wiki
`entities/`、`raw/`、`references/` 或 `card-render` 代码。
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
IMG_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
BOLD_MD_RE = re.compile(r"\*\*([^*]*)\*\*")
STAR_RE = re.compile(r"[★☆]")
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



# ---------------- 基础从者 / 礼装 / 御主礼装（阶段 B） ----------------
def _clean_md(v: str) -> str:
    v = IMG_RE.sub("", v)
    v = BOLD_MD_RE.sub(r"\1", v)
    return v.strip()


def _md_sections(text: str) -> dict[str, list[str]]:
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


def _md_table(lines: list[str]) -> dict[str, str]:
    kv: dict[str, str] = {}
    for line in lines:
        m = re.match(r"^\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*$", line)
        if not m:
            continue
        k, v = _clean_md(m.group(1)), _clean_md(m.group(2))
        if not k or not v or v == "值" or set(k) <= set("-: "):
            continue
        kv[k] = v
    return kv


def _load_alias_map(wiki: Path) -> dict[str, list[str]]:
    p = wiki / "data" / "alias_map.json"
    mapping: dict[str, list[str]] = {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return mapping
    for alias, v in data.items():
        for it in (v if isinstance(v, list) else [v]):
            if isinstance(it, dict) and it.get("id"):
                mapping.setdefault(str(it["id"]), []).append(alias)
    return mapping


def _load_formal_names(wiki: Path) -> set[str]:
    names: set[str] = set()
    for folder in ("servants", "craft-essences", "mystic-codes"):
        d = wiki / "entities" / folder
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.md")):
            if f.stem == "index":
                continue
            try:
                first = f.read_text(encoding="utf-8", errors="ignore").splitlines()[0]
            except (OSError, IndexError):
                continue
            title = first.lstrip("# ").strip()
            for part in title.split("｜"):
                part = part.strip().casefold()
                if part:
                    names.add(part)
    return names


def _rel(f: Path, wiki: Path) -> str:
    try:
        return str(f.relative_to(wiki))
    except ValueError:
        return f.name


def _cards_names(wiki: Path) -> dict[str, str]:
    try:
        cards = json.loads((wiki / "data" / "servant_cards.json").read_text(encoding="utf-8"))
    except Exception:
        return {}
    out = {}
    for sid, it in (cards.get("items") or {}).items():
        regs = it.get("regions") or {}
        model = regs.get("CN") or regs.get("CN_TL") or regs.get("JP") or {}
        if model.get("name"):
            out[str(sid)] = str(model["name"])
    return out


def build_servants_base(wiki: Path = WIKI) -> dict:
    aliases = _load_alias_map(wiki)
    formal_names = _load_formal_names(wiki)
    try:
        cards = json.loads((wiki / "data" / "servant_cards.json")
                           .read_text(encoding="utf-8")).get("items") or {}
    except Exception:
        cards = {}
    items = {}
    for f in sorted((wiki / "entities" / "servants").glob("*.md")):
        if f.stem == "index":
            continue
        text = f.read_text(encoding="utf-8", errors="ignore")
        sec = _md_sections(text)
        info = _md_table(sec.get("基础信息", []))
        num = _md_table(sec.get("数值", []))
        sid = f.stem
        title = text.splitlines()[0].lstrip("# ").strip() if text else sid
        cn_name, _, jp_name = title.partition("｜")
        cn_name, jp_name = cn_name.strip(), (jp_name or cn_name).strip()
        base = {}
        for line in text.splitlines():
            m = re.match(r"^-\s*(.+?)[：:]\s*(.*)$", line)
            if m:
                base[m.group(1).strip()] = m.group(2).strip()
        cls_m = re.search(r"职阶\*\*:\s*(?:!\[[^\]]*\]\([^)]*\)\s*)?([a-zA-Z_]+)", text)
        klass = cls_m.group(1) if cls_m else ""
        released = "国服实装**: ✅" in text
        cn_date_m = re.search(r"国服实装\*\*:\s*✅ 已实装（(\d{4}-\d{2}-\d{2})）", text)
        jp_date_m = re.search(
            r"日服实装\*\*:\s*(约\s*)?(\d{4}-\d{2}-\d{2}|未知)", text)
        upd_date_m = re.search(r"最近更新\*\*:\s*(\d{4}-\d{2}-\d{2}|未知)", text)
        cn_release_at = cn_date_m.group(1) if cn_date_m else ""
        jp_release_at = (jp_date_m.group(2) if jp_date_m and jp_date_m.group(2) != "未知" else "")
        jp_release_estimated = bool(jp_date_m and jp_date_m.group(1))
        updated_at = (upd_date_m.group(1) if upd_date_m and upd_date_m.group(1) != "未知" else "")
        rm = re.search(r"星级\*\*:\s*(★+)", text)
        rarity = len(rm.group(1)) if rm else 0
        regions = list((cards.get(sid, {}).get("regions") or {}).keys())
        if not regions and sid == "800100":
            regions = ["CN", "JP"]
        if not regions:
            continue
        align, camp, gender = "", "", ""
        parts = [x.strip() for x in base.get("属性 / 阵营 / 性别", "").split("/")]
        if len(parts) >= 3:
            align, camp, gender = parts[0], parts[1], parts[2]
        cost, gacha = None, ""
        p2 = [x.strip() for x in base.get("编队消耗 / 卡池", "").split("/")]
        if p2:
            try:
                cost = int(p2[0]) or None
            except ValueError:
                cost = None
            if len(p2) > 1:
                gacha = p2[1].replace("无法获得", "不可获得")
        own = [a.strip() for a in re.split(r"[、,，/]", base.get("别名", ""))
               if a.strip() and a.strip() != "-"]
        al_all = sorted(set(own + aliases.get(sid, [])))

        def pick(prefix: str):
            for k, v in num.items():
                if k.startswith(prefix):
                    try:
                        return int(v or 0) or None, k
                    except ValueError:
                        return None, k
            return None, ""

        atk_max, atk_key = pick("满级攻击力")
        hp_max, _hp_key = pick("满级 HP")
        m = re.search(r"Lv\.(\d+)", atk_key or "")
        cno_m = re.search(r"图鉴编号\*\*:\s*(\d+)", text)
        cno = int(cno_m.group(1)) if cno_m else None
        filtered_al = []
        for alias in al_all:
            if not alias:
                continue
            if alias.strip().casefold() in formal_names:
                continue
            if alias.isdigit() and cno is not None and int(alias) == cno:
                continue
            filtered_al.append(alias)
        items[sid] = {
            "name_cn": cn_name, "name_jp": jp_name,
            "aliases": filtered_al, "servant_class": klass, "rarity": rarity,
            "cost": cost, "alignment": align, "camp": camp, "gender": gender,
            "gacha": gacha, "traits": base.get("特性", ""),
            "atk_base": int(num.get("基础攻击力") or 0) or None,
            "atk_max": atk_max,
            "hp_base": int(num.get("基础 HP") or 0) or None,
            "hp_max": hp_max,
            "max_level": int(m.group(1)) if m else 90,
            "star_rate": num.get("出星率", ""),
            "death_rate": num.get("被即死率", ""),
            "cn_released": 1 if released else 0,
            "cn_release_at": cn_release_at,
            "jp_release_at": jp_release_at,
            "jp_release_estimated": jp_release_estimated,
            "updated_at": updated_at,
            "file": _rel(f, wiki),
        }
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": ["entities/servants", "data/alias_map.json", "data/servant_cards.json"],
        "count": len(items),
        "items": items,
    }


def build_craft_essences(wiki: Path = WIKI) -> dict:
    items = {}
    for f in sorted((wiki / "entities" / "craft-essences").glob("*.md")):
        if f.stem == "index":
            continue
        text = f.read_text(encoding="utf-8", errors="ignore")
        cid = f.stem
        base = {}
        for line in text.splitlines():
            m = re.match(r"^-\s*(.+?)[：:]\s*(.*)$", line)
            if m:
                base[m.group(1).strip()] = m.group(2).strip()
        cm = re.search(r"ID\*\*:\s*(\d+)", text)
        cid = cm.group(1) if cm else cid
        stars_m = re.search(r"星级\*\*:\s*(★+)", text)
        rarity = len(stars_m.group(1)) if stars_m else 0
        cost_m = re.search(r"COST\*\*:\s*(\d+)", text)
        cost = int(cost_m.group(1)) if cost_m else None
        released = "国服实装**: ✅" in text

        def _name(v: str) -> str:
            v = (v or "").strip()
            return "" if not v or v.startswith("—") else v

        jp_name = _name(base.get("日文原名"))
        cn_name = _name(base.get("中文名")) or jp_name
        jp_name = jp_name or cn_name
        eff = ""
        m = re.search(r"## 技能效果(.+?)(?=^## |\Z)", text, re.S | re.M)
        if m:
            body = m.group(1)
            sub = "中文" if released else "日文"
            hm = re.search(rf"^###\s*{sub}\s*$", body, re.M)
            src = body
            if hm:
                rest = body[hm.end():]
                nxt = re.search(r"^###\s*(?:中文|日文)\s*$", rest, re.M)
                src = rest[:nxt.start()] if nxt else rest
            eff = " ".join(
                re.sub(r"^\*{0,2}效果\*{0,2}[:：]\s*", "", _clean_md(x).lstrip("- ").strip())
                for x in src.splitlines()
                if re.match(r"^\s*-\s*\*{0,2}效果", x))[:300]
        items[str(cid)] = {
            "name": cn_name, "name_jp": jp_name, "rarity": rarity, "cost": cost,
            "ce_type": base.get("类型", ""), "effect": eff,
            "cn_released": 1 if released else 0, "file": _rel(f, wiki),
        }
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": ["entities/craft-essences"],
        "count": len(items),
        "items": items,
    }


def _ce_art_url(assets: dict) -> str:
    chara = (assets or {}).get("charaGraph") or {}
    flat: dict[str, str] = {}
    for _kind, group in chara.items():
        if isinstance(group, dict):
            for _k, url in group.items():
                if isinstance(url, str) and url:
                    flat[url] = url
        elif isinstance(group, str) and group:
            flat[group] = group
    if not flat:
        return ""
    for url in sorted(flat):
        if re.search(r"\da\.png$", url):
            return url
    return sorted(flat)[0]


def _ce_effects(raw: dict) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    for sk in raw.get("skills") or []:
        detail = (sk.get("detail") or "").strip()
        if not detail:
            continue
        prio = 2 if int(sk.get("priority") or 0) >= 2 else 1
        key = re.sub(r"\s+", "", detail)
        if key in seen:
            continue
        seen.add(key)
        out.append({"detail": detail, "priority": prio})
    out.sort(key=lambda e: e["priority"])
    return out


def _ce_lore(wiki: Path, region: str, ce_id: str, name_by_id: dict[str, str],
             name_by_cno: dict[str, str]) -> str:
    p = wiki / "entities" / "craft-essences" / f"{ce_id}.md"
    if not p.is_file():
        p = wiki / "entities" / "craft-essences" / region / f"{ce_id}.md"
    if not p.is_file():
        return ""
    text = p.read_text(encoding="utf-8")
    m = re.search(r"^##\s*解说\s*$([\s\S]*?)(?=^##(?!#)\s|\Z)", text, re.M)
    if not m:
        return ""
    body = m.group(1)
    sub = "中文" if region == "CN" else "日文"
    mm = re.search(rf"^###\s*{sub}\s*$([\s\S]*?)(?=^###\s|\Z)", body, re.M)
    if mm:
        body = mm.group(1)
    else:
        other = "日文" if sub == "中文" else "中文"
        mo = re.search(rf"^###\s*{other}\s*$([\s\S]*?)(?=^###\s|\Z)", body, re.M)
        if mo:
            body = mo.group(1)
    body = body.split("\n---")[0]
    lines = [ln.lstrip("> ").strip() for ln in body.splitlines()]
    lines = [x for x in lines if not x.startswith(("*数据来源", "*最后更新"))]
    text = " ".join(x for x in lines if x)

    def repl(m):
        name = name_by_id.get(m.group(1)) or name_by_cno.get(m.group(1)) or ""
        return f"「{name}」" if name else ""

    text = re.sub(r"\[servantName\s+(\d+)\]", repl, text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


def build_ce_details(wiki: Path = WIKI) -> dict:
    try:
        acq_raw = json.loads((wiki / "raw" / "acquisition" / "ces.json").read_text(encoding="utf-8"))
        acq = {str(k): (v.get("type") or "").strip() for k, v in acq_raw.items()}
    except Exception:
        acq = {}
    name_by_id = _cards_names(wiki)
    cno2sid: dict[str, str] = {}
    try:
        cno = json.loads((wiki / "data" / "servant_cno.json").read_text(encoding="utf-8"))
        for sid, val in (cno.get("items") or {}).items():
            cno2sid[str(val)] = str(sid)
    except Exception:
        pass
    name_by_cno = {cno: name_by_id.get(sid, "") for cno, sid in cno2sid.items()}
    rows: dict[str, dict] = {}
    total = 0
    for region in ("CN", "JP"):
        for f in sorted((wiki / "raw" / "craft-essences" / region).glob("*.json")):
            total += 1
            try:
                raw = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            effects = _ce_effects(raw)
            art = _ce_art_url(raw.get("extraAssets") or {})
            if art:
                art = art.replace("/CN/", "/JP/")
            skills = raw.get("skills") or []
            icon = (skills[0].get("icon") or "") if skills else ""
            if icon:
                icon = icon.replace("/CN/", "/JP/")
            if not art and not effects:
                continue
            cid = str(raw.get("id") or f.stem)
            row = {
                "id": cid,
                "collection_no": raw.get("collectionNo"),
                "name_jp": raw.get("originalName") or "",
                "art_url": art,
                "icon_url": icon,
                "atk_base": int(raw.get("atkBase") or 0),
                "atk_max": int(raw.get("atkMax") or 0),
                "hp_base": int(raw.get("hpBase") or 0),
                "hp_max": int(raw.get("hpMax") or 0),
                "lv_max": int(raw.get("lvMax") or 0),
                "effects": effects,
                "acquisition": acq.get(str(raw.get("collectionNo") or ""), ""),
                "lore": _ce_lore(wiki, region, cid, name_by_id, name_by_cno),
            }
            cur = rows.get(cid)
            if cur is None:
                rows[cid] = row
            elif region == "CN":
                cur.update(row)
            else:
                for k, v in row.items():
                    if not cur.get(k):
                        cur[k] = v
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": ["raw/craft-essences/{CN,JP}", "raw/acquisition/ces.json",
                   "entities/craft-essences"],
        "count": len(rows),
        "counts": {"raw_files": total, "stored": len(rows)},
        "items": rows,
    }


# ---------------- 御主礼装 ----------------
def _mc_table_rows(lines: list[str]) -> list[list[str]]:
    rows = []
    for line in lines:
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not cells or all(set(c) <= set("-: ") for c in cells):
            continue
        rows.append(cells)
    return rows


def _mc_section(text: str, title: str) -> list[str]:
    m = re.search(rf"^##+\s*{re.escape(title)}\s*$", text, re.M)
    if not m:
        return []
    rest = text[m.end():]
    end = re.search(r"^##+\s", rest, re.M)
    return (rest[: end.start()] if end else rest).splitlines()


def _mc_parse_md(path: Path) -> dict | None:
    text = path.read_text(encoding="utf-8")
    name = path.stem
    for line in text.splitlines():
        if line.startswith("# "):
            name = line[2:].strip()
            break
    mid = ""
    m = re.search(r"\*\*ID\*\*[：:]\s*(\d+)", text)
    if m:
        mid = m.group(1)
    info = {}
    for row in _mc_table_rows(_mc_section(text, "基本信息")):
        if len(row) >= 2:
            info[row[0]] = row[1]
    mid = mid or info.get("ID", "")
    if not mid:
        return None
    skills = []
    for row in _mc_table_rows(_mc_section(text, "技能列表")):
        if len(row) < 3 or row[0] in ("技能名",):
            continue
        skills.append({"name": row[0], "effect": row[1], "cd": row[2]})
    return {"id": str(mid), "name": info.get("名称") or name,
            "name_jp": info.get("日文名", ""), "skills": skills}


MC_RAW_TYPES = {"gainHp", "gainStar", "gainNp", "gainCp", "addNp", "subHp", "addMaxHp"}


def _mc_fmt_value(func_type: str, raw: list) -> list[str]:
    vals = [v for v in raw if v is not None]
    if not vals:
        return []
    if func_type in MC_RAW_TYPES:
        return [f"{int(v)}" for v in vals]
    if func_type == "addState" and max(vals) >= 1000:
        return [f"{int(v)}" for v in vals]
    return [f"{v / 10:g}%" for v in vals]


def _mc_parse_effects(raw_skill: dict) -> list[dict]:
    detail = raw_skill.get("unmodifiedDetail") or raw_skill.get("detail") or ""
    parts = [p.strip() for p in re.split(r"[＆&]", detail) if p.strip()]
    fns = [f for f in (raw_skill.get("functions") or [])
           if any(x.get("Value") is not None for x in (f.get("svals") or []))]
    need = sum(p.count("[{0}]") for p in parts)
    nonzero = [f for f in fns if any((x.get("Value") or 0) != 0 for x in (f.get("svals") or []))]
    if len(nonzero) >= need:
        fns = nonzero
    fi = 0
    out = []
    for part in parts:
        text = re.sub(r"\[\{0\}\]", "", part).strip()
        vals: list[str] = []
        if "[{0}]" in part and fi < len(fns):
            vals = _mc_fmt_value(fns[fi].get("funcType", ""),
                                 [x.get("Value") for x in fns[fi]["svals"]])
            fi += 1
        out.append({"text": text, "vals": vals})
    return out


def build_mystic_codes(wiki: Path = WIKI) -> dict:
    raw: dict[str, dict] = {}
    p = wiki / "raw" / "mystic-codes" / "all.json"
    if p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            for item in data if isinstance(data, list) else []:
                raw[str(item.get("id"))] = item
        except Exception:
            pass
    items = {}
    for md in sorted((wiki / "entities" / "mystic-codes").glob("*.md")):
        if md.stem == "index":
            continue
        info = _mc_parse_md(md)
        if not info:
            continue
        r = raw.get(info["id"], {})
        raw_skills = {sk.get("name"): sk for sk in (r.get("skills") or [])}
        for sk in info["skills"]:
            src = raw_skills.get(sk["name"])
            sk["effects"] = _mc_parse_effects(src) if src else []
            if src and src.get("coolDown"):
                sk["cd"] = "→".join(str(x) for x in src["coolDown"])
        assets = r.get("extraAssets") or {}
        icon = (assets.get("item") or {}).get("female") or (assets.get("item") or {}).get("male") or ""
        figure = (assets.get("masterFigure") or {}).get("female") or (assets.get("masterFigure") or {}).get("male") or ""
        items[info["id"]] = {
            "name": info["name"],
            "name_jp": r.get("originalName") or info["name_jp"] or "",
            "lv_max": int(r.get("maxLv") or 0),
            "detail": (r.get("detail") or "").strip(),
            "icon_url": icon, "figure_url": figure,
            "skills": info["skills"], "file": _rel(md, wiki),
        }
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": ["entities/mystic-codes", "raw/mystic-codes/all.json"],
        "count": len(items),
        "items": items,
    }



# ---------------- 别名清理例外（wiki 主编译，FGOUID fix_default_aliases 使用） ----------------
def build_alias_exceptions(wiki: Path = WIKI) -> dict:
    p = wiki / "overrides" / "alias_exceptions.json"
    keep: list[str] = []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        keep = [str(x) for x in (data.get("keep") or []) if str(x).strip()]
    except Exception:
        keep = []
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "source": ["overrides/alias_exceptions.json"],
        "count": len(keep),
        "keep": keep,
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
    sb = build_servants_base(WIKI)
    _write("servants_base.json", sb)
    ce = build_craft_essences(WIKI)
    _write("craft_essences.json", ce)
    cd = build_ce_details(WIKI)
    _write("ce_details.json", cd)
    mc = build_mystic_codes(WIKI)
    _write("mystic_codes.json", mc)
    ax = build_alias_exceptions(WIKI)
    _write("alias_exceptions.json", ax)
    print(f"✓ db contracts: voices={voices['count']} bond_bonus={bb['count']} "
          f"bondce={bc['count']} events={eg['counts']['events']} gacha={eg['counts']['gacha']} "
          f"servants={sb['count']} ce={ce['count']} ce_details={cd['count']} "
          f"mystic={mc['count']} alias_exceptions={ax['count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
