"""从 ~/fgo-wiki 的 MD 实体生成 data/<servant_id>.json（卡片数据源）。

原则：文本数据全部从 MD 文件解析，不读 Atlas API、不做数值补算。
例外（MD 未收录的字段）：宝具日文原名从 raw/*.json 兜底，缺则留空。

用法：
  .venv/bin/python build_data.py 100100          # 内部 ID
  .venv/bin/python build_data.py 100100 --no-assets
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WIKI = Path(os.environ.get("FGO_WIKI", str(Path.home() / "fgo-wiki"))).expanduser()
ASSETS = ROOT / "assets"

RANK_RE = re.compile(r"^(EX|[A-E]\+{0,2})$")

# fgo-wiki MD 里有些宝具效果标题直接是 Atlas 的 funcType（damageNp / gainStar …），
# 那是数据缺口不是效果名。这里按游戏内标准叫法兜底，方向/目标不明确的一律中性表述。
FUNC_LABELS = {
    "damageNp": "对敌方发动强大的攻击",
    "damageNpIndividual": "对敌方单体发动强大的攻击",
    "damageNpIndividualSum": "对敌方单体发动强大的攻击",
    "damageNpPierce": "对敌方发动无视防御的攻击",
    "gainStar": "获得暴击星",
    "gainNp": "宝具值增加",
    "lossNp": "宝具值减少",
    "lossHp": "HP 减少",
    "delayNpturn": "延迟宝具充能",
    "subState": "解除状态",
    "instantDeath": "即死效果",
    "forceInstantDeath": "必定即死",
    "moveToLastSubmember": "移动到替补席最后",
    "addState": "付与状态",
}
FUNC_KEY_RE = re.compile(r"^[a-z][A-Za-z0-9_]*$")


def resolve_func_key(desc: str, np_kind: str = "") -> str:
    """把 funcType 标题翻成中文；none 返回空串（该效果整条丢弃）。"""
    if desc == "none":
        return ""
    label = FUNC_LABELS.get(desc)
    if label is None:
        return desc                      # 不是内部键，原样返回
    # 攻击类：按宝具类型补「单体/全体」，这是游戏内固定说法，不算编造
    if desc.startswith("damageNp") and "单体" not in label:
        if "对人" in np_kind:
            return "对敌方单体发动超强大的攻击"
        if np_kind.endswith("宝具"):
            return "对敌方全体发动强大的攻击"
    return label
VALUE_RE = re.compile(r"^[+\-]?\d+(?:\.\d+)?\s*(?:%|個|个|星|枚|次|回合)?$")     # 无等级差异的固定值行
TABLE_ROW = re.compile(r"^\|(.+)\|\s*$")


def has_kana(t: str) -> bool:
    """是否含日文假名（用来判定字段是真日文还是中文占位）。"""
    return any("\u3040" <= c <= "\u30ff" for c in t or "")


def _wiki(p: str) -> Path:
    return WIKI / p


def _table_rows(block: str) -> list[list[str]]:
    rows = []
    for line in block.splitlines():
        m = TABLE_ROW.match(line.strip())
        if not m:
            continue
        cells = [c.strip() for c in m.group(1).split("|")]
        if all(set(c) <= set("-: ") for c in cells):      # 分隔行
            continue
        rows.append(cells)
    return rows


def _kv(rows: list[list[str]]) -> dict[str, str]:
    out = {}
    for r in rows:
        if len(r) >= 2 and r[0]:
            out[r[0]] = r[1]
    return out


def _section(text: str, title: str) -> str:
    """取 `## title` 到下一个同级标题之间的内容。"""
    m = re.search(rf"^##\s+{re.escape(title)}\s*$(.*?)(?=^##\s+\S|\Z)", text, re.S | re.M)
    return m.group(1) if m else ""


def parse_skills(text: str, keep_all: bool = False) -> list[dict]:
    """解析持有技能：去掉「国服未实装」与「强化前」旧版本，只留当前国服版本。"""
    body = _section(text, "持有技能")
    superseded = set(re.findall(r"◈\s*强化前：(\S+)", text))      # 被强化顶掉的旧技能名
    # 「⚠ 国服未实装：日服已强化为「X」」里的 X 是日服版本，国服不出
    unimplemented = set(re.findall(r"国服未实装：日服已强化为「(.+?)」", text))

    blocks, cur, pending_old = [], None, None
    for line in body.splitlines():
        st = line.strip()
        if st.startswith("◈") and "强化前" in st:
            # 标记后面紧跟的那个块才是旧版本；不能把后面的技能 2/3 一起丢掉
            pending_old = st.split("：", 1)[1].strip() if "：" in st else None
            continue
        m = re.match(r"^###\s+!\[\]\((\S+?)\)\s+(.+?)\s{2,}充能时间：([\d→\-]+)\s*$", st)
        if m:
            head = m.group(2).strip()
            old = bool(pending_old) and head == pending_old
            if old:
                pending_old = None
            cur = {"icon_url": m.group(1), "head": head,
                   "cd": m.group(3), "lines": [], "superseded": old}
            blocks.append(cur)
            continue
        if cur is not None:
            cur["lines"].append(line)

    if not blocks:                       # 手维护格式（多形态从者）
        return _parse_slot_skills(body)

    skills = []
    for b in blocks:
        parts = b["head"].split()
        rank = parts[-1] if parts and RANK_RE.match(parts[-1]) else ""
        name = " ".join(parts[:-1]) if rank else b["head"]
        full = f"{name} {rank}".strip()
        # 同名技能有时是「当前版本 + 强化前旧版本」，只能按位置判断，不能按名字一刀切
        if not keep_all and (b.get("superseded")
                             or name in unimplemented or full in unimplemented):
            continue

        effects, pending = [], None
        for line in b["lines"]:
            s = line.strip()
            if not s:
                continue
            if s.startswith("|"):
                rows = _table_rows(s)
                if rows and rows[0] and rows[0][0].startswith("Lv.1"):
                    continue
                if rows and rows[0] and rows[0][0].startswith("Lv.") is False:
                    vals = rows[0]
                    if pending is None:
                        pending = {"desc": "", "values": None}
                        effects.append(pending)
                    pending["values"] = vals
                    pending = None
                continue
            if s.startswith(("⚠", "◈", "开放条件", "此技能由", "###", "##")):
                continue
            if VALUE_RE.match(s):                      # 固定值（如「宝具值增加」下的 30%）
                if effects and effects[-1]["values"] is None and not effects[-1].get("fixed"):
                    effects[-1]["fixed"] = s
                else:
                    effects.append({"desc": "", "values": None, "fixed": s})
                pending = None
                continue
            st = re.sub(r"[▲△]", "", s).strip()
            if effects and re.fullmatch(r"[+\-]?\d+(?:\.\d+)?\s*(?:HP|%|個|个|次|星|枚)?", st):
                effects[-1]["fixed"] = st          # 独立成行的数值：属于上一条效果
                continue
            effects.append({"desc": re.sub(r"<[^>]*>", "", st).strip(), "values": None})
            pending = effects[-1]

        skills.append({
            "name": name,
            "rank": rank,
            "cd": b["cd"],
            "icon": b["icon_url"].rsplit("/", 1)[-1],
            "effects": [e for e in effects if e["desc"] or e["values"] or e.get("fixed")],
        })
    return skills




def _current_skills_from_raw(sid: str, region: str, text: str,
                             parsed: list[dict], raw_data: dict | None = None) -> list[dict]:
    """日服 MD 会把「强化前/强化后」的技能都列出来，卡片只该显示当前版本。

    以 raw 里每个技能 num 的最高 priority 版本为准（名字通常带阶级后缀），
    从 MD 全量块里挑出对应名字并去重；匹配不上时退回普通解析结果。
    """
    if raw_data is not None:
        rd = raw_data
    else:
        raw = _wiki(f"raw/servants/{region}/{sid}.json")
        if not raw.exists():
            return parsed
        try:
            rd = json.loads(raw.read_text(encoding="utf-8"))
        except Exception:
            return parsed
    best: dict[int, tuple[int, str]] = {}
    for sk in rd.get("skills") or []:
        num = int(sk.get("num") or 0)
        pri = int(sk.get("priority") or 0)
        name = str(sk.get("name") or "").strip()
        if name and (num not in best or pri > best[num][0]):
            best[num] = (pri, name)
    want = {v[1] for v in best.values() if v[1]}
    if not want:
        return parsed

    all_blocks = parse_skills(text, keep_all=True)
    out, seen = [], set()
    for sk in all_blocks:
        full = f"{sk['name']} {sk['rank']}".strip()
        if (sk["name"] in want or full in want) and full not in seen:
            out.append(sk)
            seen.add(full)
    if not out:                       # 名字格式差异过大时退回
        return parsed
    # 把匹配到的当前版本排回「技能 num」顺序更符合直觉；MD 顺序一般已是如此
    return out


def _parse_slot_skills(body: str) -> list[dict]:
    """手维护格式（玛修这种多形态从者）：`| 槽位 | 技能 | 阶级 | 充能 |` 概览表
    + `**技能1 · 名称**` 分块。同名槽位若带「（强化后）」则取强化后那版。
    """
    # 概览表：槽位 → (阶级, 充能)
    meta: dict[str, tuple[str, str]] = {}
    for r in _table_rows(body):
        if len(r) >= 4 and r[0].startswith("技能"):
            meta[r[0].replace("（强化后）", "").strip()] = (r[2].strip(), r[3].strip())

    parts = re.split(r"^\*\*技能(\d+)(（强化后）)?\s*·\s*(.+?)\*\*\s*(?:（[^）]*）)?\s*$", body, flags=re.M)
    slots: dict[int, dict] = {}
    for i in range(1, len(parts) - 3, 4):
        num, _, name, content = int(parts[i]), parts[i + 1], parts[i + 2].strip(), parts[i + 3]
        rank, cd = meta.get(f"技能{num}", ("", ""))
        mr = re.search(r"\s+(EX|[A-E]\+{0,2})$", name)   # 名字里可能带阶级
        if mr:
            name, rank = name[: mr.start()].strip(), rank or mr.group(1)
        effects, cur = [], None
        for line in content.splitlines():
            st = line.strip()
            if not st:
                continue
            if st.startswith("|"):
                rows = _table_rows(st)
                if rows and cur is not None and not rows[0][0].startswith(("Lv.1", "槽位")):
                    cur["values"] = rows[0]
                continue
            mf = re.match(r"^(?:固定值|概率)[:：]\s*(.+)$", st)
            if mf and cur is not None:
                cur["fixed"] = mf.group(1).strip()
                continue
            mb = re.match(r"^(.+?)[:：]\s*(\d[\d.%]*)$", st)
            if mb and cur is not None and "付与" in mb.group(1):
                cur["fixed"] = f'{mb.group(1)} {mb.group(2)}'.strip()
                continue
            cur = {"desc": re.sub(r"[▲△]", "", st).strip(), "values": None}
            effects.append(cur)
        slots[num] = {"icon": "", "name": name, "rank": rank, "cd": cd,
                      "effects": [e for e in effects if e["desc"]]}
    return [slots[k] for k in sorted(slots)]




_PROFILE_CACHE: dict[str, dict] = {}


def _raw_profile(sid: str, region: str = "CN") -> dict:
    """raw JSON 里的 profile（画师/声优），MD 缺字段时兜底。"""
    key = f"{region}/{sid}"
    if key not in _PROFILE_CACHE:
        prof = {}
        path = _wiki(f"raw/servants/{region}/{sid}.json")
        if path.is_file():
            try:
                prof = (json.loads(path.read_text(encoding="utf-8")).get("profile") or {})
            except Exception:
                prof = {}
        _PROFILE_CACHE[key] = prof
    return _PROFILE_CACHE[key]


_APPEND_VALUE_PH = re.compile(r"\{\{1:Value:[a-z]\}\}%?")


def _format_append_val(v, func_type: str = "") -> str | None:
    """追加技能数值：gainNp/lossNp 按 /100，暴击星按原值，其余按 /10（与 generate.py 一致）。"""
    if v is None:
        return None
    if isinstance(v, str):
        try:
            v = int(v)
        except ValueError:
            return str(v)
    div = 100 if func_type in ("gainNp", "lossNp") else (0 if func_type == "gainStar" else 10)
    if div == 0:
        return str(v)
    val = v / div
    return f"{int(val)}%" if val == int(val) else f"{val:.1f}%"


def parse_append_skills(sid: str, region: str = "CN",
                        raw_data: dict | None = None) -> list[dict]:
    """追加技能（appendPassive）：名称/官方描述/图标/Lv.1~10 主数值。

    MD 的追加技能段对共享技能只写引用，部分描述还留着 ``{{1:Value:m}}`` 占位；
    结构化数值在 raw 里，所以这里直接读 raw，保证 5 条和数值准确。
    """
    if raw_data is not None:
        data = raw_data
    else:
        fp = _wiki(f"raw/servants/{region}/{sid}.json")
        if not fp.is_file():
            return []
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            return []
    out: list[dict] = []
    for i, ap in enumerate(data.get("appendPassive") or [], start=1):
        sk = ap.get("skill") or {}
        name = sk.get("name") or sk.get("originalName") or ""
        detail = sk.get("detail") or ""
        icon = Path(str(sk.get("icon") or "")).name
        values: list[str] = []
        label = ""
        for fn in sk.get("functions") or []:
            popup = str(fn.get("funcPopupText") or "").strip()
            raw_vals = [s.get("Value") for s in (fn.get("svals") or [])
                        if s.get("Value") is not None]
            if not popup or not raw_vals:
                continue
            if any(isinstance(v, (int, float)) and v >= 100000 for v in raw_vals):
                continue
            fmt = [_format_append_val(v, str(fn.get("funcType") or "")) for v in raw_vals]
            fmt = [x for x in fmt if x is not None]
            if not fmt:
                continue
            values, label = fmt[:10], popup
            break
        if values:
            detail = _APPEND_VALUE_PH.sub(values[0], detail).strip()
        else:
            detail = re.sub(r"\{\{.*?\}\}", "", detail).strip()
        if not name:
            continue
        out.append({
            "no": i,
            "name": name,
            "name_jp": name if region == "JP" else "",
            "detail": detail,
            "icon": icon,
            "values": values or None,
            "values_label": label or None,
        })
    return out


def _class_skill_funcs(skill_id: int, region: str = "CN") -> list[dict]:
    """职阶技能的部分 function Value 是「子技能 ID」（如逆光 970733）。

    子技能 JSON 缓存在 raw/skills/<region>/<id>.json；这里只读缓存，不在
    生成契约时联网。缺缓存时视为无拆分数据，卡片显示「数值暂缺」。
    """
    fp = _wiki(f"raw/skills/{region}/{int(skill_id)}.json")
    if not fp.is_file():
        return []
    try:
        d = json.loads(fp.read_text(encoding="utf-8"))
    except Exception:
        return []
    out: list[dict] = []
    for fn in d.get("functions") or []:
        label = str(fn.get("funcPopupText") or "").strip()
        vals = [s.get("Value") for s in (fn.get("svals") or [])
                if s.get("Value") is not None]
        if not label or not vals:
            continue
        out.append({"type": str(fn.get("funcType") or ""),
                    "label": label, "value": vals[0]})
    return out


def parse_class_skills(sid: str, region: str = "CN",
                       raw_data: dict | None = None) -> list[dict]:
    """职阶技能（classPassive）：数量不固定，无等级/CD。

    只保留图标、名称、官方描述、固定效果值；职阶技能的 functions 里
    有时 Value 是子技能 ID（如逆光），需展开 raw/skills 缓存。
    """
    if raw_data is not None:
        data = raw_data
    else:
        fp = _wiki(f"raw/servants/{region}/{sid}.json")
        if not fp.is_file():
            return []
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            return []
    out: list[dict] = []
    for i, cp in enumerate(data.get("classPassive") or [], start=1):
        name = str(cp.get("name") or cp.get("originalName") or "").strip()
        if not name:
            continue
        detail = str(cp.get("detail") or cp.get("unmodifiedDetail") or "").strip()
        detail = re.sub(r"\{\{.*?\}\}", "", detail).strip()
        icon = Path(str(cp.get("icon") or "")).name
        funcs: list[dict] = []
        for fn in cp.get("functions") or []:
            label = str(fn.get("funcPopupText") or "").strip()
            vals = [s.get("Value") for s in (fn.get("svals") or [])
                    if s.get("Value") is not None]
            if not label or not vals:
                continue
            # 950000+ 的 Value 是子技能 ID，不是效果数值
            if any(isinstance(v, (int, float)) and 950000 <= v < 1000000
                   for v in vals):
                funcs.extend(_class_skill_funcs(int(vals[0]), region))
                continue
            if any(isinstance(v, (int, float)) and v >= 100000 for v in vals):
                continue
            funcs.append({"type": str(fn.get("funcType") or ""),
                          "label": label, "value": vals[0]})
        out.append({"no": i, "id": int(cp.get("id") or 0), "name": name,
                    "name_jp": name if region == "JP" else "",
                    "detail": detail, "icon": icon, "funcs": funcs})
    return out


def parse_np(text: str, sid: str, region: str = "CN") -> dict:
    """解析宝具。

    多宝具模组的从者（玉兔/卫宫这种，MD 里是「**宝具模组 1/2**」分段）会把每个模组
    各解析一遍，首个作为主宝具，全部放在 ``modules`` 里，由渲染层逐块出图。
    """
    body = _section(text, "宝具")
    mods = re.split(r"^\*\*宝具模组\s*(\d+)\*\*\s*$", body, flags=re.M)
    if len(mods) > 2:
        blocks = [(mods[i], mods[i + 1]) for i in range(1, len(mods) - 1, 2)]
        parsed = []
        for no, block in blocks:
            np = _parse_np_block(block, sid, region)
            np["module"] = int(no)
            parsed.append(np)
        first = dict(parsed[0])
        first["modules"] = parsed
        return first
    return _parse_np_block(body, sid, region)


def _parse_np_block(body: str, sid: str, region: str = "CN") -> dict:
    """解析单个宝具块：优先取「强化后」段，无则取「未强化/强化前」段。"""
    parts = re.split(r"^\*\*(未强化|强化前|强化后)\*\*\s*$", body, flags=re.M)
    # parts = [前言, 标签1, 内容1, 标签2, 内容2, ...]
    segs = [(parts[i].strip(), parts[i + 1]) for i in range(1, len(parts) - 1, 2)]
    if not segs:
        segs = [("", body)]
    pick = next((seg for seg in segs if seg[0] == "强化后"), segs[-1])
    label, block = pick
    note = {"未强化": "", "强化前": "", "强化后": "强化后"}.get(label, "")

    m = re.search(r"^###\s+!\[\]\((\S+?)\)\s+(.+)$", block, re.M)
    name = m.group(2).strip() if m else ""
    info = _kv(_table_rows(block))
    rank = info.get("等级", "")
    card = info.get("卡色", "")
    kind = info.get("类型", "")

    effects = []
    for line in block.splitlines():
        s2 = line.strip()
        if not s2 or s2.startswith(("###", "|---")):
            continue
        if s2.startswith("|"):                      # 数值行 / 属性表
            rows = _table_rows(s2)
            if not rows or rows[0][0] in ("属性", "等级", "卡色", "类型"):
                continue
            if re.match(r"^(Lv\.1|OC1)", rows[0][0]):
                continue
            if effects and effects[-1]["values"] is None:
                effects[-1]["values"] = rows[0]
            continue
        mf = re.match(r"^(?:固定值|概率)[:：]\s*(.+)$", s2)
        if mf and effects:
            effects[-1]["fixed"] = mf.group(1).strip()
            continue
        me = re.match(r"^\*\*(.+?)\*\*\s*(?:<(.+?)>)?\s*$", s2)
        if me:
            inner, outer_hint = me.group(1), me.group(2)
            mh = re.search(r"<(.+?)>", inner)       # hint 写在加粗内部的写法
            hint = outer_hint or (mh.group(1) if mh else "")
            desc = re.sub(r"<[^>]*>", "", inner).strip()
            desc = re.sub(r"[▲△◆◇]+\s*$", "", desc).strip()
            resolved = resolve_func_key(desc, kind)
            effects.append({"desc": resolved,
                            "hint": f"〈{hint.strip()}〉" if hint else "",
                            "values": None,
                            "_drop": not resolved})
            continue

    sub = ""
    raw = _wiki(f"raw/servants/{region}/{sid}.json")
    if raw.exists():
        try:
            rd = json.loads(raw.read_text(encoding="utf-8"))
            nps = rd.get("noblePhantasms") or []
            if nps:
                np0 = nps[0]
                cn, orig, ruby = (np0.get("name") or "", np0.get("originalName") or "",
                                  np0.get("ruby") or "")
                sub = "　／　".join([x for x in (orig if orig and orig != cn else "", ruby) if x])
        except Exception:
            sub = ""

    scope = ""
    for e in effects:                       # 攻击范围看含「全体/单体」的那条效果
        d = e["desc"]
        if "全体" in d:
            scope = "全体攻击"
            break
        if "单体" in d:
            scope = "单体攻击"
            break

    chips = []
    if card:
        chips.append([card, f"c-{card.lower()}"])
    if kind:
        chips.append([kind, "c-blue"])
    if scope:
        chips.append([scope, "c-ghost"])

    # 用 raw 的函数表校正：Atlas 里 Rate<0 表示「上一层成功后追加的一层」，
    # wiki MD 会把它写成独立效果（名字还是错的），这里按索引对齐后丢掉。
    raw_np = _wiki(f"raw/servants/{region}/{sid}.json")
    if raw_np.exists() and effects:
        try:
            rd = json.loads(raw_np.read_text(encoding="utf-8"))
            nps = rd.get("noblePhantasms") or []
            picked = next((n for n in nps if n.get("rank") == rank), nps[-1] if nps else None)
            funcs = (picked or {}).get("functions") or []
            if len(funcs) == len(effects):
                for e, f in zip(effects, funcs):
                    sv = (f.get("svals") or [{}])[0]
                    rate = sv.get("Rate")
                    if isinstance(rate, (int, float)) and rate < 0:
                        e["_drop"] = True
                        continue
                    # 数值随血量变化的（如恺撒「HP 越少成功率越高」）：MD 只写了 0%，按 raw 补公式
                    low = sv.get("RatioHPLow")
                    if low and str(e.get("fixed", "")).strip() in ("0%", "0", ""):
                        e["fixed"] = f"{low / 10:g}%×(1-当前HP/最大HP)"
        except Exception:
            pass

    kept = []
    for e in effects:
        if e.pop("_drop", False):
            continue
        # 「【效果根据状态变化】」是说明行不是效果；状态已写在每条效果名前
        if re.fullmatch(r"【效果根据状态变化】", (e.get("desc") or "").strip()):
            continue
        if e["desc"] or e["values"] or e.get("fixed"):
            kept.append(e)

    # wiki 的强化后宝具段落有时把同一效果写两遍（生成器缺陷，数值还会被截成 10%），
    # 同名的只留信息量最大的一条：有 5 档数值 > 有固定值 > 什么都没有。
    def _score(e: dict) -> tuple:
        return (1 if e.get("values") else 0, len(e.get("values") or []), 1 if e.get("fixed") else 0)

    best: dict[str, tuple] = {}
    order: list[str] = []
    for e in kept:
        k = e["desc"]
        if k not in best:
            best[k] = (_score(e), e)
            order.append(k)
        elif _score(e) > best[k][0]:
            best[k] = (_score(e), e)
    kept = [best[k][1] for k in order]
    return {"name": name, "sub": sub, "rank": rank, "note": note, "chips": chips,
            "effects": kept}


def _jp_raw(sid: str) -> dict:
    fp = _wiki(f"raw/servants/JP/{sid}.json")
    if not fp.exists():
        return {}
    try:
        return json.loads(fp.read_text(encoding="utf-8"))
    except Exception:
        return {}


_GEN_MOD = None


def _ensure_fgo_deps() -> None:
    try:
        import fgo_api_types  # noqa: F401
        return
    except ImportError:
        pass
    for cand in (os.environ.get("FGO_DEPS"), os.path.expanduser("~/fgo/.deps"),
                 os.path.expanduser("~/fgo/.deps")):
        if cand and Path(cand).is_dir() and cand not in sys.path:
            sys.path.insert(0, cand)


def _servant_md(region: str, sid: str):
    """工具入口：raw → 旧版临时 MD（仅内存），避免读已删除的 CN/JP 目录。"""
    global _GEN_MOD
    p = _wiki(f"raw/servants/{region}/{sid}.json")
    if not p.is_file():
        return None
    if _GEN_MOD is None:
        _ensure_fgo_deps()
        spec = importlib.util.spec_from_file_location("wiki_generate", _wiki("generate.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
        mod.WIKI = str(WIKI)
        _GEN_MOD = mod
    try:
        return _GEN_MOD.generate(json.loads(p.read_text(encoding="utf-8")))
    except Exception:
        return None


def load_jp(sid: str) -> dict:
    """读日服 MD / raw，取真日文名（从者 / 技能 / 宝具）。

    有些从者的日文名与中文名同形（伊吹童子就是汉字），MD 里没有假名可判，
    这时退到日服 raw 的 ruby（「イブキドウジ」）当副标题，避免名字下面空着。
    """
    raw = _jp_raw(sid)
    name_jp = ""
    t = _servant_md("JP", sid) or ""
    if t:
        base = _kv(_table_rows(_section(t, "基础信息")))
        for cand in (base.get("名称", ""), base.get("原始名称（日文）", "")):
            if has_kana(cand):                   # 名称被人工改成中文时退回原始名称
                name_jp = cand
                break
    if not name_jp:
        for cand in (raw.get("originalName", ""), raw.get("name", "")):
            if cand and has_kana(cand):
                name_jp = cand
                break
    if not name_jp:
        ruby = (raw.get("ruby") or "").strip()
        if has_kana(ruby) and ruby != raw.get("name"):
            name_jp = ruby
    jp_np = parse_np(t, sid, region="JP") if t else {"name": "", "name_jp": "", "sub": "", "rank": "", "note": "", "chips": [], "effects": []}
    return {"name_jp": name_jp, "skills": parse_skills(t, keep_all=True) if t else [],
            "np": jp_np}



def _skill_sig(sk: dict) -> tuple:
    """技能签名：(等级, 充能, 全部效果数值链) —— 中日两版据此配对，避免同名同数值撞车。"""
    chain = tuple(tuple(e["values"]) if e.get("values") else () for e in sk.get("effects", []))
    return (sk.get("rank", ""), sk.get("cd", ""), chain)


def _clean_ce_effect(text: str, name: str = "", klass: str = "") -> str:
    """礼装效果文本清洗：wiki 模板残留的 [servantName 704000](狂战士) 换成「摩根(Berserker)」。"""
    text = (text or "").strip()
    lead = False
    m = re.match(r"\[servantName\s+\d+\]\(([^)]*)\)", text)
    if m:
        lead = True
        label = name
        if klass:
            label = f"{name}({klass.capitalize()})"
        text = label + text[m.end():]
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)     # 其它 markdown 链接去掉
    if lead and not text.startswith("只有"):
        text = "只有" + text
    return re.sub(r"\s+", " ", text).strip()


def parse_bond(text: str, sid: str, name: str = "", klass: str = "",
               region: str = "CN") -> dict:
    m = re.search(r"\*\*羁绊礼装\*\*:\s*\[\[礼装/(\d+)\]\]", text)
    if not m:
        return {}
    ce_id = m.group(1)
    other = "JP" if region == "CN" else "CN"
    ce_md = _wiki(f"entities/craft-essences/{ce_id}.md")
    if not ce_md.exists():
        return {}
    ct = ce_md.read_text(encoding="utf-8")
    head = ct.splitlines()[0].lstrip("# ").strip().split("｜", 1)[0]
    m_type = re.search(r"^- 类型：(.+)$", ct, re.M)
    m_rar = re.search(r"\*\*星级\*\*:\s*(★+)", ct)
    m_cost = re.search(r"\*\*COST\*\*:\s*(\d+)", ct)
    meta = {"类型": m_type.group(1).strip() if m_type else "",
            "星级": m_rar.group(1) if m_rar else "",
            "COST": m_cost.group(1) if m_cost else ""}
    img = ""
    raw = _wiki(f"raw/craft-essences/{region}/{ce_id}.json")
    if not raw.exists():
        raw = _wiki(f"raw/craft-essences/{other}/{ce_id}.json")
    if raw.exists():
        try:
            rd = json.loads(raw.read_text(encoding="utf-8"))
            img = (rd.get("extraAssets", {}).get("charaGraph", {}).get("equip") or {}).get(ce_id, "")
        except Exception:
            img = ""
    # 羁绊礼装的效果文本（卡片上要显示，替代原来的「Lv.10 / 类型星级COST」废话）
    effect = ""
    for header in ("未破效果", "满破效果"):
        sec = _section(ct, header)
        m_eff = re.search(r"\*\*效果\*\*[：:]\s*(.+)", sec)
        if m_eff:
            effect = re.sub(r"\[最大解放\]", "", m_eff.group(1)).strip()
            break
    if not effect:
        body = _section(ct, "技能效果")
        m_eff = re.search(r"\*\*效果\*\*[：:]\s*(.+)", body)
        if m_eff:
            effect = re.sub(r"\[最大解放\]", "", m_eff.group(1)).strip()
    return {"name": head, "type": meta.get("类型", ""), "rarity": meta.get("星级", ""),
            "cost": meta.get("COST", ""), "img_url": img, "ce_id": ce_id,
            "effect": _clean_ce_effect(effect, name, klass)}


def _subsection(text: str, header: str) -> str:
    """取 `header` 开始到下一个同级 `### `/`## ` 之间的内容。"""
    m = re.search(rf"^{header}\s*$(.*?)(?=^###\s|^##\s|\Z)", text, re.M | re.S)
    return m.group(1) if m else ""


def _np_meta_from_table(part: str, name: str) -> dict:
    """从「| 宝具 | 上标 | 卡色 | 类型 | 阶级 | 种类 |」表里取该宝具的元数据。"""
    for r in _table_rows(part):
        if len(r) >= 5 and r[0].replace("（强化后）", "") == name:
            return {"card": r[2], "type": r[3], "rank": r[4],
                    "kind": r[5] if len(r) > 5 else ""}
    return {}


def _parse_manual_np(part: str) -> dict | None:
    """解析手维护（玛修）宝具段：**名称**（时机）+ 效果行 / 「效果|数值」表。"""
    blocks = re.split(r"^\*\*(.+?)\*\*(?:（(.+?)）)?\s*$", part, flags=re.M)
    items = [(blocks[i].strip(), (blocks[i + 1] or "").strip(), blocks[i + 2])
             for i in range(1, len(blocks) - 2, 3)]
    if not items:
        return None
    name, tag, body = items[-1]

    effects: list[dict] = []
    lines = [l.strip() for l in body.splitlines()]
    i = 0
    while i < len(lines):
        st = lines[i]
        if not st or st.startswith(">"):
            i += 1
            continue

        if st.startswith("|"):
            block = []
            while i < len(lines) and lines[i].startswith("|"):
                block.append(lines[i])
                i += 1
            rows = _table_rows("\n".join(block))
            if not rows:
                continue
            head = rows[0]

            if head and head[0] == "效果":            # 「| 效果 | 数值 |」表
                for r in rows[1:]:
                    if not r:
                        continue
                    desc = re.sub(r"〈.+?〉", "", r[0]).strip()
                    val = r[1].strip() if len(r) > 1 else ""
                    if re.match(r"^(OC1|Lv\.1)", val):
                        nums = [n for n in re.findall(r"[\d.]+%?", val) if re.search(r"\d", n)]
                        effects.append({"desc": desc, "hint": "", "values": nums})
                    elif val in ("∅", "", "—"):
                        effects.append({"desc": desc, "hint": "", "values": None})
                    else:
                        effects.append({"desc": desc, "hint": "", "values": None, "fixed": val})
                continue

            if head and (head[0].startswith(("OC1", "Lv.1", "宝具", "槽位"))):
                if head[0].startswith(("OC1", "Lv.1")) and effects and effects[-1].get("values") is None:
                    effects[-1]["values"] = [c for c in rows[1][:5]] if len(rows) > 1 else None
                continue        # 元数据表 / 表头行：忽略

            # 其他两列小表当作 描述|数值
            for r in rows:
                if len(r) >= 2 and r[0]:
                    effects.append({"desc": re.sub(r"〈.+?〉", "", r[0]).strip(),
                                    "hint": "", "values": None, "fixed": r[1].strip()})
            continue

        m1 = re.match(r"^(.+?):\s*(.+)$", st)
        if m1:
            effects.append({"desc": m1.group(1).strip(), "hint": "",
                            "values": None, "fixed": m1.group(2).strip()})
            i += 1
            continue
        hint = re.search(r"〈(.+?)〉", st)
        effects.append({"desc": re.sub(r"〈.+?〉", "", st).strip(),
                        "hint": f"〈{hint.group(1)}〉" if hint else "", "values": None})
        i += 1

    meta = _np_meta_from_table(part, name)
    text_all = meta.get("kind", "") + "".join(e["desc"] for e in effects)
    scope = "全体攻击" if "全体" in text_all else ("单体攻击" if "单体" in text_all else "")
    chips = []
    if meta.get("card"):
        chips.append([meta["card"], f"c-{meta['card'].lower()}"])
    if meta.get("kind"):
        chips.append([meta["kind"], "c-blue"])
    if scope:
        chips.append([scope, "c-ghost"])
    return {"name": name, "sub": tag, "rank": meta.get("rank", ""), "note": "", "chips": chips,
            "effects": [e for e in effects if e["desc"] or e.get("values") or e.get("fixed")]}


def parse_forms(text: str) -> list[dict]:
    """多形态从者（玛修）：MD 里 `### 【基础形象】/【奥特瑙斯】/【Paladin】` 各一套技能+宝具。"""
    sk_body = _section(text, "持有技能")
    np_body = _section(text, "宝具")
    names = re.findall(r"^###\s*【(.+?)】\s*$", sk_body, re.M)
    if len(names) < 2:
        return []

    forms = []
    for name in names:
        sk_part = _subsection(sk_body, r"###\s*【" + re.escape(name) + r"】")
        skills = _parse_slot_skills(sk_part)
        if not skills:
            continue
        np_part = _subsection(np_body, r"###\s*" + re.escape(name))
        np = _parse_manual_np(np_part) or {}
        forms.append({"form": name, "skills": skills, "np": np})
    return forms


def _acq_path() -> Path:
    """获取途径快照的位置（按 FGO_WIKI / 本机 wiki 目录兼容不同运行身份）。"""
    cands = [
        Path(os.environ.get("FGO_WIKI", "")) / "raw" / "acquisition" / "servants.json",
        WIKI / "raw" / "acquisition" / "servants.json",
        Path(os.path.expanduser("~/fgo-wiki/raw/acquisition/servants.json")),
        Path(os.path.expanduser("~/fgo-wiki/raw/acquisition/servants.json")),
    ]
    for p in cands:
        if p.is_file():
            return p
    return cands[1]


def _acq_method(cno) -> str:
    """获取途径：Mooncell 快照的 method 字段（期间限定/剧情限定/圣晶石常驻/活动赠送…）。"""
    try:
        d = json.loads(_acq_path().read_text(encoding="utf-8"))
        return (d.get(str(cno), {}).get("method") or "").replace("<br>", " / ").strip()
    except Exception:
        return ""


def parse_servant(sid: str, region: str = "CN", text: str | None = None,
                  raw_data: dict | None = None, translated: bool = False) -> dict:
    """解析从者卡片模型。text 由调用方传入（raw 现生成）；不传则读旧区服 MD。"""
    if text is None:
        text = _servant_md(region, sid)
        if text is None:
            raise FileNotFoundError(f"raw/servants/{region}/{sid}.json")

    name = text.splitlines()[0].lstrip("# ").strip()
    h3 = text.splitlines()[2]
    coll = int(re.search(r"\*\*图鉴编号\*\*:\s*(\d+)", h3).group(1))
    icon_m = re.search(r"!\[\]\((\S*?classes/[a-z_]+?\.png)\)", h3)
    class_icon_url = icon_m.group(1) if icon_m else ""
    cls_m = re.search(r"classes/([a-z]+)_([a-z]+)\.png", h3)
    klass = cls_m.group(1) if cls_m else ""
    rarity = h3.count("★")

    base = _kv(_table_rows(_section(text, "基础信息")))
    stats = _kv(_table_rows(_section(text, "数值")))

    # MD 里图片名是小写（quick/arts/buster），模板和渲染按首字母大写取图标
    _CARD_CASE = {"quick": "Quick", "arts": "Arts", "buster": "Buster", "extra": "Extra"}
    cards = [_CARD_CASE.get(m.group(1).lower(), m.group(1))
             for m in re.finditer(r"cards/(\w+)\.png", base.get("指令卡", ""))]
    traits = [t.strip() for t in base.get("特性", "").split("、") if t.strip()]

    hexes = [[k, stats.get(k, "")] for k in ("筋力", "耐久", "敏捷", "魔力", "幸运")]

    # 满级等级跟着从者上限走（1★60 / 2★65 / 3★70 / 4★80 / 5★90），取 MD 里最高的「满级」键
    lv = "90"
    _best = 0
    for k in stats:
        m = re.match(r"满级攻击力\(Lv\.(\d+)\)", k)
        if m and int(m.group(1)) > _best:
            _best = int(m.group(1))
    if _best:
        lv = str(_best)
    atk = stats.get(f"满级攻击力(Lv.{lv})", "")
    hp = stats.get(f"满级 HP(Lv.{lv})", "")

    shiryo = _section(text, "资料")
    artist = re.search(r"\*\*画师\*\*:\s*(\S+)", shiryo)
    cv = re.search(r"\*\*声优\*\*:\s*(\S+)", shiryo)

    vis = _section(text, "视觉资源")
    art_urls = re.findall(r"CharaGraph/\d+/(\S+?\.png)", vis)
    # 立绘必须按区服取：JP-only 从者的图在 JP 桶里，写死 CN 会 404（卡片空白）
    art_url = (f"https://static.atlasacademy.io/{region}/CharaGraph/{sid}/{art_urls[-1]}"
               if art_urls else "")

    jp = load_jp(sid)
    jp_map = {_skill_sig(k): k["name"] for k in jp.get("skills", [])}

    # 技能 id 跨服一致，优先用它配日文名；id 缺失（如日服已强化换代）再退签名匹配
    cn_ids, jp_by_id = {}, {}
    for rg, bucket in (("CN", "cn"), ("JP", "jp")):
        fp = _wiki(f"raw/servants/{rg}/{sid}.json")
        if not fp.exists():
            continue
        try:
            rj = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            continue
        if bucket == "cn":
            # CN raw 里同时含「强化前」旧技能，不能按索引对齐，用中文名建表
            cn_ids = {x.get("name", ""): x.get("id") for x in (rj.get("skills") or [])}
        else:
            jp_by_id = {x.get("id"): x.get("name", "") for x in (rj.get("skills") or [])}

    cn_skills = parse_skills(text)
    if region != "CN":
        cn_skills = _current_skills_from_raw(sid, region, text, cn_skills, raw_data=raw_data)
    for sk in cn_skills:
        key = cn_ids.get(sk["name"]) if isinstance(cn_ids, dict) else None
        if not key:                             # 名称不完全一致（如带等级后缀差异）再按前缀找
            for nm, sid_v in (cn_ids.items() if isinstance(cn_ids, dict) else []):
                if nm.split()[0] == sk["name"].split()[0] and nm.split()[-1] == sk.get("rank", ""):
                    key = sid_v
                    break
        sk["name_jp"] = (jp_by_id.get(key) or jp_map.get(_skill_sig(sk)) or "")

    np_cn = parse_np(text, sid, region=region)
    np_jp = jp.get("np") or {}
    np_cn["name_jp"] = np_jp.get("name", "")
    ruby = np_jp.get("sub", "")                 # JP raw 的 ruby（读音/英文名）
    np_cn["sub"] = "　／　".join(x for x in (np_cn["name_jp"], ruby) if x) or np_cn.get("sub", "")

    forms = parse_forms(text)
    if forms:                      # 多形态（玛修）：卡片按形态各出一张，技能/宝具以最终形态为准
        cn_skills = forms[-1]["skills"] or cn_skills
        np_cn = forms[-1]["np"] or np_cn

    append_skills = parse_append_skills(sid, region, raw_data=raw_data)
    class_skills = parse_class_skills(sid, region, raw_data=raw_data)
    if region == "CN":
        jp_raw = _jp_raw(sid)
        jp_class = {int(x.get("id") or 0): x.get("name", "")
                    for x in (jp_raw.get("classPassive") or [])}
        # appendPassive 的编号与 CN/JP 顺序一致；按 no 对齐（两服数组顺序一致）
        jp_append_list = (jp_raw.get("appendPassive") or [])
        for i, sk in enumerate(append_skills):
            if i < len(jp_append_list):
                jsk = jp_append_list[i].get("skill") or {}
                sk["name_jp"] = str(jsk.get("name") or "")
        for sk in class_skills:
            sk["name_jp"] = str(jp_class.get(int(sk.get("id") or 0)) or "")

    return {
        "servant_id": int(sid),
        "collection_no": coll,
        "no": f"{coll:03d}",
        "name": name,
        "name_jp": jp.get("name_jp") or base.get("原始名称（日文）", ""),
        "class": klass,
        "rarity": rarity,
        "gender": base.get("性别", ""),
        "alignment": base.get("属性", ""),
        "camp": base.get("阵营", ""),
        "limited": _acq_method(coll) or base.get("卡池", ""),
        "traits": traits,
        "cards": cards,
        "atk": int(atk.replace(",", "")) if atk.replace(",", "").isdigit() else atk,
        "hp": int(hp.replace(",", "")) if hp.replace(",", "").isdigit() else hp,
        "level": lv,
        "hex": hexes,
        "npgain": stats.get("NP获得率(攻击)", ""),
        "skills": cn_skills,
        "append_skills": append_skills,
        "class_skills": class_skills,
        "np": np_cn,
        "forms": forms or None,
        "artist": (artist.group(1) if artist else "") or _raw_profile(sid, region).get("illustrator", ""),
        "cv": (cv.group(1) if cv else "") or _raw_profile(sid, region).get("cv", ""),
        "bond": parse_bond(text, sid, name, klass, region),
        "art_url": art_url,
        "class_icon_url": class_icon_url,
        "art_pos": "50% 5%",
        **({"translated": True} if translated else {}),
    }


def _download(url: str, dest: Path) -> bool:
    if not url:
        return False
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            dest.write_bytes(r.read())
        return True
    except Exception as e:
        print(f"  ! 下载失败 {url}: {e}", file=sys.stderr)
        return False


def fetch_assets(d: dict) -> None:
    ASSETS.mkdir(exist_ok=True)
    # 职阶图标：优先用 fgo-wiki 本地素材（按稀有度取金/银/铜），其次 CDN
    klass = (d.get("class", "") or "").lower()
    rarity = int(d.get("rarity", 5))
    tier = "gold" if rarity >= 4 else ("silver" if rarity == 3 else "bronze")
    if klass:
        dest = ASSETS / f"{klass}_{tier}.png"
        local = WIKI / "assets/classes" / dest.name
        if not dest.exists():
            if local.exists():
                shutil.copy(local, dest)
                print(f"  职阶图标 → assets/{dest.name}（wiki 本地）")
            elif d.get("class_icon_url") and _download(d["class_icon_url"], dest):
                print(f"  职阶图标 → assets/{dest.name}（CDN）")
    sid = d.get("servant_id")
    wiki_srv = Path(os.path.expanduser("~/fgo-wiki/assets/servants"))
    wiki_srv.mkdir(parents=True, exist_ok=True)

    def _from_library(name: str, url: str, dest: Path) -> bool:
        """素材库优先：assets/servants 里已有就直接复制，没有就下载到库里再复制。"""
        lib = wiki_srv / name
        if not lib.exists():
            if not url or not _download(url, lib):
                return False
        shutil.copy(lib, dest)
        return True

    if d.get("art_url") and _from_library(f"art_{sid}.png", d["art_url"], ASSETS / f"art_{sid}.png"):
        print(f"  立绘 → assets/art_{sid}.png（{d['art_url'].rsplit('/',1)[-1]}）")
    for sk in d["skills"]:
        icon = sk["icon"]
        dest = ASSETS / icon
        if dest.exists():
            continue
        url = next((u for u in
                    (f"https://static.atlasacademy.io/CN/SkillIcons/{icon}",
                     f"https://static.atlasacademy.io/JP/SkillIcons/{icon}")), "")
        if _download(url, dest):
            print(f"  技能图标 → assets/{icon}")
    img = d.get("bond", {}).get("img_url")
    if img and _from_library(f"bondce_{sid}.png", img, ASSETS / f"bond_ce_{sid}.png"):
        print(f"  羁绊礼装 → assets/bond_ce_{sid}.png")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("servant_id")
    ap.add_argument("--no-assets", action="store_true")
    a = ap.parse_args()

    d = parse_servant(a.servant_id)
    if not a.no_assets:
        fetch_assets(d)

    out = ROOT / "data" / f"{a.servant_id}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"{out}  No.{d['no']} {d['name']} {d['class']} ★{d['rarity']}")
    print(f"  技能 {len(d['skills'])}： " + " / ".join(f"{s['name']} {s['rank']} cd{s['cd']}" for s in d["skills"]))
    print(f"  宝具 {d['np']['rank']} {d['np']['name']}（{len(d['np']['effects'])} 条效果）")
    print(f"  羁绊礼装 {d['bond'].get('name','—')} {d['bond'].get('rarity','')} COST {d['bond'].get('cost','')}")


if __name__ == "__main__":
    sys.exit(main())
