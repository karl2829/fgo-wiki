#!/usr/bin/env python3
"""Canonical v2 样例：单文件、去重、双语、进度。

- 数值/材料/图标只保留一份（国服优先；国服未实装用日服）
- 技能/宝具：中文说明 + 日文说明 + 数值表一份
- 资料/语音：中文段 / 日文段
- 进度：国服状态 + 强化本日期 + 参考档期
- 数值差异进 `## 待核查`
"""
import json
import os
import re
import sys
from pathlib import Path

WIKI = Path(os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki")))
OUT = WIKI / "entities" / "servants_canonical_v2"
def _cn_progress():
    try:
        d = json.loads((WIKI / "data" / "progress.json").read_text(encoding="utf-8"))
        return str(d.get("cn_progress") or "2025-12-31")
    except Exception:
        return "2025-12-31"


CN_PROGRESS = _cn_progress()   # 国服已推进到日服 2025-12 进度
_ACQ = None


def _acq_map():
    global _ACQ
    if _ACQ is None:
        try:
            _ACQ = json.loads((WIKI / "raw" / "acquisition" / "servants.json").read_text(encoding="utf-8"))
        except Exception:
            _ACQ = {}
    return _ACQ


def _item_maps():
    def load(name):
        try:
            rows = json.loads((WIKI / "raw" / "items" / name).read_text(encoding="utf-8"))
            return {str(r.get("id")): (r.get("name") or "") for r in rows}
        except Exception:
            return {}
    return load("all.json"), load("jp_all.json")


ITEM_CN, ITEM_JP = _item_maps()


def add_item_jp(table: str) -> str:
    """给材料表加「日文名称」列；ID 为空的行留空。"""
    lines = table.splitlines()
    if not lines:
        return table
    header = [c.strip() for c in lines[0].strip().strip("|").split("|")]
    if "ID" not in header or "道具名称" not in header:
        return table
    idx_id = header.index("ID")
    idx_name = header.index("道具名称")
    out = []
    for li, line in enumerate(lines):
        if not line.strip().startswith("|"):
            out.append(line)
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if li == 0:
            cells.insert(idx_name + 1, "日文名称")
        elif li == 1:
            cells.insert(idx_name + 1, "------")
        else:
            iid = cells[idx_id] if idx_id < len(cells) else ""
            jp = ITEM_JP.get(iid, "") if iid.isdigit() else ""
            if not jp and idx_name < len(cells):
                jp = cells[idx_name]          # JP 独有材料：原名就是日文
            cells.insert(idx_name + 1, jp or "—")
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


def add_material_names(body: str) -> str:
    """把材料需求里的每张表都加上日文名称列。"""
    out, cur = [], []
    for line in body.splitlines():
        if line.strip().startswith("|"):
            cur.append(line)
        else:
            if cur:
                out.append(add_item_jp("\n".join(cur)))
                cur = []
            out.append(line)
    if cur:
        out.append(add_item_jp("\n".join(cur)))
    return "\n".join(out)


def _raw(region, sid):
    try:
        return json.loads((WIKI / "raw" / "servants" / region / f"{sid}.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def _qinfo(qid):
    if not qid:
        return {}
    p = WIKI / "raw" / "atlas" / "quests_JP" / f"{qid}.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}
    import datetime
    ts = int(d.get("openedAt") or 0)
    dt = datetime.datetime.fromtimestamp(ts, datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y-%m-%d") if ts else "未知"
    return {"name": d.get("name") or "", "type": d.get("type") or "", "date": dt}


def _versions(entries, key="skills"):
    out = {}
    for e in entries or []:
        num = int(e.get("num") or 0)
        out.setdefault(num, []).append(e)
    for v in out.values():
        v.sort(key=lambda x: int(x.get("priority") or 0))
    return out


def _np_versions(d):
    out = {}
    for n in d.get("noblePhantasms") or []:
        num = int(n.get("num") or 0)
        out.setdefault(num, []).extend(n.get("npSvts") or [n])
    for v in out.values():
        v.sort(key=lambda x: int(x.get("priority") or 0))
    return out


def strength_history(sid, cn, jp):
    """返回 [(类型, 名称, 日期, 状态)]：技能/宝具强化、宝具解放（主线）。"""
    if not cn or not jp:
        return []
    rows = []
    for kind, getter in (("技能强化本", lambda d: _versions(d.get("skills"))),
                         ("宝具强化本", _np_versions)):
        cv, jv = getter(cn), getter(jp)
        for num in sorted(set(jv) & set(cv)):
            c_max = int(cv[num][-1].get("priority") or 0)
            for ver in jv[num]:
                pr = int(ver.get("priority") or 0)
                qid = int(ver.get("condQuestId") or 0)
                if not qid or pr <= c_max:
                    continue
                qi = _qinfo(qid)
                nm = qi.get("name") or ""
                typ = qi.get("type") or ""
                # 只收强化关卡，以及「宝具解放」类主线（玛修这种）
                is_strength = ("強化" in nm) or ("强化" in nm) or typ == "strengthen"
                is_np_unlock = kind == "宝具强化本" and typ == "main"
                if not (is_strength or is_np_unlock):
                    continue
                label = "宝具解放" if is_np_unlock else kind
                rows.append((label, nm or f"#{qid}", qi.get("date") or "未知", "✅ 已实装"))
    return rows


def read(region, sid):
    p = WIKI / "entities" / "servants" / region / f"{sid}.md"
    return p.read_text(encoding="utf-8") if p.is_file() else None


def sections(text):
    lines = text.splitlines()
    head, i = [], 0
    while i < len(lines) and not lines[i].startswith("## "):
        head.append(lines[i]); i += 1
    out, cur, buf = [], None, []
    for line in lines[i:]:
        m = re.match(r"^##\s+(.+?)\s*$", line)
        if m:
            if cur is not None: out.append((cur, "\n".join(buf).rstrip()))
            cur, buf = m.group(1).strip(), []
        elif cur is not None:
            buf.append(line)
    if cur is not None: out.append((cur, "\n".join(buf).rstrip()))
    return head, out


def sec(secs, title):
    for t, b in secs:
        if t == title: return b
    return ""


def subs(body):
    out, cur, buf = [], None, []
    for line in body.splitlines():
        if line.startswith("### "):
            if cur is not None: out.append((cur, "\n".join(buf).rstrip()))
            cur, buf = line[4:].strip(), []
        elif cur is not None:
            buf.append(line)
    if cur is not None: out.append((cur, "\n".join(buf).rstrip()))
    return out


def strip_icon(s):
    return re.sub(r"!\[[^\]]*\]\([^)]*\)\s*", "", s).strip()


def tables(body):
    out, cur = [], []
    for line in body.splitlines():
        if line.strip().startswith("|"):
            cur.append(line)
        elif cur:
            out.append("\n".join(cur)); cur = []
    if cur: out.append("\n".join(cur))
    return out


def textlines(body):
    out = []
    for line in body.splitlines():
        s = line.strip()
        if not s or s == "---" or s.startswith("|") or s.startswith("### "):
            continue
        out.append(line.rstrip())
    return out


def kv(body):
    d = {}
    for line in body.splitlines():
        m = re.match(r"^\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*$", line)
        if not m: continue
        k, v = m.group(1).strip(), m.group(2).strip()
        if k and not (k == "属性" and v == "值") and not set(k) <= set("-: "):
            d[k] = v
    return d


def bullet(lines, indent="  "):
    out = []
    for line in lines:
        s = line.strip()
        if s:
            out.append(f"{indent}- {s}")
    return out


def icon_of(kvbase, key):
    v = kvbase.get(key, "")
    m = re.search(r"!\[[^\]]*\]\(([^)]+)\)", v)
    return m.group(1) if m else ""


def build(sid, cn=None, jp=None, cn_official=None, cn_translated=False, dates=None):
    """cn 可以是官方 CN MD 或 JP-only 的中文试译 MD。

    cn_official 决定「国服实装」/进度等状态；必须由官方 CN raw 是否存在决定，
    不能因为传入了试译文本而被判成已实装。

    dates 是 ``data/servant_dates.json`` 的 item，含国服/日服首次可获得日期与
    资料最近更新时间；不传时只写状态（兼容旧测试和单独调用）。
    """
    if cn_official is None:
        cn_official = bool(cn)
    if cn is None:
        cn = read("CN", sid)
    if jp is None:
        jp = read("JP", sid)
    if not cn and not jp: return None
    display_cn = bool(cn)
    released = bool(cn_official)
    hc, sc = sections(cn) if cn else ([], [])
    hj, sj = sections(jp) if jp else ([], [])
    cn_name = hc[0].lstrip("# ").strip() if hc else ""
    jp_name = hj[0].lstrip("# ").strip() if hj else ""
    name_cn = cn_name or jp_name
    name_jp = jp_name or cn_name
    src_h = hc or hj
    head = next((x for x in src_h if x.startswith(">")), "")
    base_cn = kv(sec(sc, "基础信息")) if cn else {}
    base_jp = kv(sec(sj, "基础信息")) if jp else {}
    base = dict(base_jp)
    base.update({k: v for k, v in base_cn.items() if v not in ("", "-")})
    if not base.get("卡池"):
        m = (_acq_map().get(str(base.get("图鉴编号") or "")) or {}).get("method")
        if m:
            base["卡池"] = m
    # 职阶图标只保留一份：有中文展示用中文源，否则日服
    class_icon = icon_of(base_cn if display_cn else base_jp, "职阶")
    klass = base.get("职阶", "")
    klass = re.sub(r"!\[[^\]]*\]\([^)]*\)\s*", "", klass).strip()
    stars = base.get("星级", "")
    cards = base.get("指令卡", "")
    card_icons = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", cards)
    if not display_cn:  # 国服未实装且无试译：用日服图标
        card_icons = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", base_jp.get("指令卡", ""))

    out = [f"# {name_cn}" + (f"｜{name_jp}" if name_jp != name_cn else ""), ""]
    icon_md = f"![{klass}]({class_icon}) " if class_icon else ""
    out.append(f"> **图鉴编号**: {base.get('图鉴编号','')} | **职阶**: {icon_md}{klass} | **星级**: {stars}")
    dates = dates if isinstance(dates, dict) else {}
    cn_date = str(dates.get("cn_release_at") or "").strip() if released else ""
    jp_date = str(dates.get("jp_release_at") or "").strip()
    updated = str(dates.get("updated_at") or "").strip()
    cn_text = '✅ 已实装' if released else '❌ 未实装'
    if released:
        cn_text += f"（{cn_date or '未知'}）"
    out.append(f"> **国服实装**: {cn_text}")
    if jp_date:
        jp_text = ("约 " if dates.get("jp_release_estimated") else "") + jp_date
    else:
        jp_text = "未知"
    out.append(f"> **日服实装**: {jp_text}")
    out.append(f"> **最近更新**: {updated or '未知'}")

    # 基础
    out += ["", "## 基础", ""]
    if display_cn:
        cn_line = name_cn + ("（日服试译，非官方）" if cn_translated and not released else "")
    else:
        cn_line = '—（未实装，无中文译名）'
    out.append(f"- 中文名：{cn_line}")
    out.append(f"- 日文原名：{name_jp}")
    out.append(f"- 属性 / 阵营 / 性别：{base.get('属性','')} / {base.get('阵营','')} / {base.get('性别','')}")
    out.append(f"- 编队消耗 / 卡池：{base.get('编队消耗','')} / {base.get('卡池','')}")
    al = base.get("别名", "").strip()
    if al and al != "-":
        out.append(f"- 别名：{al}")
    traits_cn = [x for x in base.get('特性','').split('、') if x]
    traits_jp = [x for x in base_jp.get('特性','').split('、') if x]
    extra = [t for t in traits_jp if t and t not in traits_cn]
    out.append(f"- 特性：{'、'.join(traits_cn) if traits_cn else '、'.join(traits_jp)}")
    if extra:
        out.append(f"- 未实装追加特性：{'、'.join(extra)}（日服已实装，国服未实装）")
    if card_icons:
        out.append("- 指令卡：" + " ".join(f"![]({u})" for u in card_icons))

    # 数值
    stats = sec(sc, "数值") or sec(sj, "数值")
    if stats:
        out += ["", "## 数值", "", stats.strip()]

    # 技能 / 宝具
    cn_raw, jp_raw = _raw("CN", sid), _raw("JP", sid)
    for title in ("持有技能", "宝具"):
        bcn, bjp = sec(sc, title), sec(sj, title)
        if not bcn and not bjp: continue
        out += ["", f"## {title}", ""]
        sb_cn, sb_jp = subs(bcn) if bcn else [], subs(bjp) if bjp else []
        if title == "持有技能":
            vcn, vjp = _versions(cn_raw.get("skills")), _versions(jp_raw.get("skills"))
        else:
            # num 97/98 是特殊/NPC 宝具占位，不是正常宝具版本，剔除避免同名重复
            vcn = {k: v for k, v in _np_versions(cn_raw).items() if k in (1, 8)}
            vjp = {k: v for k, v in _np_versions(jp_raw).items() if k in (1, 8)}

        def group(blocks, vers):
            g, i = {}, 0
            for num in sorted(vers):
                g[num] = blocks[i:i + len(vers[num])]
                i += len(vers[num])
            return g

        # 试译 MD 没有官方 CN raw 的版本表，展示分组沿用 JP 的版本顺序
        gcn = group(sb_cn, vjp if (cn_translated and not released) else vcn)
        gjp = group(sb_jp, vjp)
        for num in sorted(set(gcn) | set(gjp)):
            bc, bj = gcn.get(num, []), gjp.get(num, [])
            if not bc and not bj:
                continue
            lc = bc[-1] if bc else None
            lj = bj[-1] if bj else None
            hcn = strip_icon(lc[0]) if lc else ""
            hjp = strip_icon(lj[0]) if lj else ""
            head_line = f"### {hcn}" + (f"｜{hjp}" if hjp and hjp != hcn else "")
            out += [head_line, ""]
            body_cn = lc[1] if lc else ""
            body_jp = lj[1] if lj else ""
            tl_cn, tl_jp = textlines(body_cn), textlines(body_jp)
            if title == "宝具":
                for tb in tables(body_cn)[:1] or tables(body_jp)[:1]:
                    out += [tb, ""]
            if tl_cn:
                out.append("- 中文说明（日服试译）：" if (cn_translated and not released)
                           else "- 中文说明：")
                out += bullet(tl_cn)
            else:
                out.append("- 中文说明：—（未实装）")
            if tl_jp:
                out.append("- 日文说明：")
                out += bullet(tl_jp)
            if title == "持有技能":
                cd = re.search(r"充能时间：([0-9→]+)", hcn + " " + hjp)
                if cd: out.append(f"- 充能：{cd.group(1)}")
            pc = int(vcn[num][-1].get("priority") or 0) if num in vcn else 0
            pj = int(vjp[num][-1].get("priority") or 0) if num in vjp else 0
            if not vcn:
                status = "❌ 未实装"
            elif pc >= pj:
                status = "✅ 已实装"
            else:
                qid = int((vjp[num][-1] or {}).get("condQuestId") or 0)
                qi = _qinfo(qid)
                status = "❌ 未实装" if (qi.get("date") or "9999") > CN_PROGRESS else "✅ 按国服进度已实装"
            out.append(f"- 国服：{status}")
            # 强化历史（非最新版本）
            hist = []
            n_hist = max(len(bc), len(bj)) - 1
            for i in range(n_hist):
                nm_cn = strip_icon(bc[i][0]) if i < len(bc) else ""
                nm_jp = strip_icon(bj[i][0]) if i < len(bj) else ""
                nm = nm_cn + (f"｜{nm_jp}" if nm_jp and nm_jp != nm_cn else "")
                qid = 0
                for vers in (vcn.get(num, []), vjp.get(num, [])):
                    if i < len(vers):
                        qid = qid or int(vers[i].get("condQuestId") or 0)
                qi = _qinfo(qid) if qid else {}
                hist.append((nm, qi.get("date") or "未知", "中"))
            if hist:
                out.append("- 强化历史：")
                for nm, dt, tag in hist:
                    out.append(f"  - {nm}（{dt}）")
            # 数值：国服现行一份；日服版本更高时补日服最新
            tbs = tables(body_cn) or tables(body_jp)
            if title == "宝具":
                tbs = tbs[1:] if len(tbs) > 1 else []
            seen = set()
            tbs = [tb for tb in tbs if not (tb in seen or seen.add(tb))]
            if tbs:
                out += ["", "#### 数值（国服现行）" if vcn else "#### 数值", ""]
                for tb in tbs:
                    out += [tb, ""]
            if pj > pc:
                jtb = tables(body_jp)
                if title == "宝具":
                    jtb = jtb[1:] if len(jtb) > 1 else []
                jtb = [tb for tb in jtb if tb not in tbs]
                if jtb:
                    out += ["", "#### 日本最新数值（未实装）", ""]
                    for tb in jtb:
                        out += [tb, ""]

    # 职阶 / 追加 / 资料 / 语音
    for title in ("职阶技能", "追加技能", "资料", "语音"):
        bcn, bjp = sec(sc, title), sec(sj, title)
        # 试译只覆盖技能/宝具；资料/语音未翻译时不能把日文标成中文
        if cn_translated and not released and title in ("资料", "语音"):
            bcn = ""
        if not bcn and not bjp: continue
        out += ["", f"## {title}", ""]
        if bcn:
            out += ["### 中文" + ("（日服试译）" if (cn_translated and not released)
                                  and title in ("职阶技能", "追加技能") else ""), ""] + textlines(bcn)
        if bjp:
            out += ["### 日文", ""] + textlines(bjp)

    # 视觉资源：一份，日服优先（国服兜底 URL 记录在待核查/备注）
    vis = sec(sj, "视觉资源") or sec(sc, "视觉资源")
    if vis:
        out += ["", "## 视觉资源（日服优先）", "", vis.strip()]

    # 材料：一份，国服优先
    mats = sec(sc, "材料需求") or sec(sj, "材料需求")
    if mats:
        out += ["", "## 材料需求", "", add_material_names(mats.strip())]

    # 进度
    rows = [("从者实装", "✅ 已实装" if released else "❌ 未实装", "")]
    try:
        d = json.loads((WIKI / "data" / "strengthenings.json").read_text(encoding="utf-8"))
        item = (d.get("items") or {}).get(str(sid))
        if item:
            for p in item.get("pending", []):
                nm = p.get("quest_name") or p.get("name_cn") or ""
                dt = p.get("opened_date") or "未知"
                kind = "技能强化本" if p.get("kind") == "skill" else "宝具强化本"
                if dt != "未知" and dt <= CN_PROGRESS:
                    rows.append((kind, "✅ 已实装（按国服进度）", f"{nm}（{dt}）"))
                else:
                    rows.append((kind, "❌ 未实装", f"{nm}（参考上线 {dt}）"))
    except Exception:
        pass
    seen = {(a, c) for a, b, c in rows}
    for kind, nm, dt, st in strength_history(sid, _raw("CN", sid), _raw("JP", sid)):
        note = f"{nm}（{dt}）"
        if (kind, note) not in seen:
            rows.append((kind, st, note))
            seen.add((kind, note))
    out += ["", "## 进度", "", "| 项目 | 国服状态 | 备注 |", "|---|---|---|"]
    out += [f"| {a} | {b} | {c} |" for a, b, c in rows]

    # 待核查：数值差异（CN/JP 的数值表文本不同）
    st_cn, st_jp = sec(sc, "数值"), sec(sj, "数值")
    if released and jp and st_cn != st_jp:
        out += ["", "## 待核查", "", "> ⚠ 国服/日服数值表存在差异，需人工确认哪份正确。"]
    text = "\n".join(out).rstrip() + "\n"
    # 最终文件在 entities/servants/{id}.md：相对 assets 路径少一层
    return text.replace("../../../assets/", "../../assets/")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    ids = sys.argv[1:]
    if not ids:
        print("用法: canonical_v2.py <id> ...")
        return 1
    for sid in ids:
        md = build(sid)
        if md is None:
            print(f"✗ {sid}: 无 MD"); continue
        p = OUT / f"{sid}.md"
        p.write_text(md, encoding="utf-8")
        print(f"✓ {sid} → {p} ({len(md)} 字符)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
