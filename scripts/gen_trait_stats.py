#!/usr/bin/env python3
"""生成 FGO 特性反向索引与机器契约（entities/traits + data/traits.json）。

用法: python3 gen_trait_stats.py [特性名...]
    不带参数 = 全量生成特性 MD、index.md、data/traits.json
    带参数   = 只生成指定特性 MD（index/契约不重写）

数据源: FGO_WIKI/raw/servants/{CN,JP}/*.json
- 收录范围：canonical 从者（collectionNo > 0，CN 优先、JP 补缺；共 489 位）
- 常规 trait: base + traitAdd + ascensionAdd.individuality.{ascension,costume}
- 组合特性: alignment/gender/class/attribute 条件，任一形态满足即算
- 部分灵基/灵衣才有：仅在基础形态不满足时标 `仅部分形态:...`
- Mooncell 补充只走脚本内显式 MOONCELL_SUPPLEMENT，不猜
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys
import collections
from datetime import datetime

FGO_WIKI = os.path.expanduser(os.environ.get('FGO_WIKI', '~/fgo-wiki'))
RAW = os.path.join(FGO_WIKI, 'raw', 'servants')
OUT = os.path.join(FGO_WIKI, 'entities', 'traits')
DATA_DIR = os.path.join(FGO_WIKI, 'data')
TRAITS_JSON = os.path.join(DATA_DIR, 'traits.json')
META = os.path.join(DATA_DIR, 'artifacts_meta.json')
SCHEMA_VERSION = 1

# ---------- 1. 加载 trait 翻译表 ----------
TRAIT_NAME_CN = {}
TRAIT_BLACKLIST = set()
with open(os.path.join(FGO_WIKI, 'generate.py'), encoding='utf-8') as f:
    src = f.read()
m = re.search(r'TRAIT_NAME_CN\s*=\s*\{(.*?)\n\}', src, re.S)
if m:
    for k, v in re.findall(r'"([^"]+)"\s*:\s*"([^"]*)"', m.group(1)):
        TRAIT_NAME_CN[k] = v
m = re.search(r'TRAIT_BLACKLIST\s*=\s*\{(.*?)\n\}', src, re.S)
if m:
    TRAIT_BLACKLIST = set(re.findall(r'"([^"]+)"', m.group(1)))

# Mooncell 标准名修正 + 别名标注
# NAME_OVERRIDES: trait_key -> (标准显示名, 别名标注)
NAME_OVERRIDES = {
    'havingAnimalsCharacteristics': ('兽科从者', '动物特性'),
    'genderCaenisServant': ('性别不明（凯妮斯型）', '性别不明·凯尼斯'),
    'demonicBeastServant': ('魔兽型从者', '兽科'),
}

# Atlas API 缺失、Mooncell 明确判定的补充名单（人工核验；必须保留来源说明）
MOONCELL_SUPPLEMENT = {
    'hasCostume': [161, 346, 408, 437, 444],
    '混沌且七骑士_extra': [81],
}

# ---------- 2. 加载 canonical 从者（含 per-stage traits） ----------
class Servant:
    __slots__ = ['cno', 'sid', 'name', 'className', 'classId', 'region',
                 'base_traits', 'stages']


def load_servants():
    servants = {}
    for region in ('CN', 'JP'):
        for fn in glob.glob(os.path.join(RAW, region, '*.json')):
            try:
                with open(fn, encoding='utf-8') as f:
                    d = json.load(f)
            except Exception:
                continue
            try:
                cno = int(d.get('collectionNo') or 0)
            except (TypeError, ValueError):
                continue
            if cno <= 0:
                continue
            if cno in servants and region == 'JP':
                continue
            sv = Servant()
            sv.cno = cno
            sv.sid = str(d.get('id') or os.path.splitext(os.path.basename(fn))[0])
            sv.name = str(d.get('name') or '')
            sv.className = str(d.get('className') or '')
            sv.classId = d.get('classId')
            sv.region = region
            base = set()
            for t in d.get('traits') or []:
                if isinstance(t, dict) and t.get('name'):
                    base.add(t['name'])
            for ta in d.get('traitAdd') or []:
                for t in ta.get('trait') or []:
                    if isinstance(t, dict) and t.get('name'):
                        base.add(t['name'])
            sv.base_traits = frozenset(base)
            stages = []
            ind = (d.get('ascensionAdd') or {}).get('individuality') or {}
            asc = ind.get('ascension') or {}
            for k in sorted(asc.keys(), key=lambda x: int(x) if str(x).isdigit() else x):
                stage_name = f"第{int(k) + 1}阶段" if str(k).isdigit() else str(k)
                stages.append((stage_name, frozenset(
                    t['name'] for t in (asc[k] or []) if isinstance(t, dict) and t.get('name'))))
            cost = ind.get('costume') or {}
            for cid, lst in cost.items():
                stages.append((f"灵衣{cid}", frozenset(
                    t['name'] for t in (lst or []) if isinstance(t, dict) and t.get('name'))))
            sv.stages = stages
            servants[cno] = sv
    return servants


SERVANTS = load_servants()

# ---------- 3. 职阶 ----------
CLASS_ORDER = ['saber', 'archer', 'lancer', 'rider', 'caster', 'assassin',
               'berserker', 'ruler', 'avenger', 'alterEgo', 'moonCancer',
               'foreigner', 'pretender', 'shielder', 'beast', 'beastI', 'beastII',
               'beastIIIL', 'beastIIIR', 'beastIV', 'beastEresh', 'beastVII',
               'unBeastOlgaMarie', 'uOlgaMarieFlareCollection',
               'uOlgaMarieGrandCollection', 'uOlgaMarieAquaCollection',
               'uOlgaMarieStellarCollection', 'loreGrandCaster', 'unknown']
CLASS_CN = {
    'saber': '剑士', 'archer': '弓兵', 'lancer': '枪兵', 'rider': '骑兵',
    'caster': '魔术师', 'assassin': '暗杀者', 'berserker': '狂战士',
    'ruler': '裁定者', 'avenger': '复仇者', 'alterEgo': 'Alterego',
    'moonCancer': 'MoonCancer', 'foreigner': '降临者', 'pretender': 'Pretender',
    'shielder': '盾兵', 'beast': 'Beast', 'beastI': 'BeastⅠ',
    'beastII': 'BeastⅡ', 'beastIIIL': 'BeastⅢ／L', 'beastIIIR': 'BeastⅢ／R',
    'beastIV': 'BeastⅣ', 'beastEresh': 'Beast(埃列什基伽勒)',
    'beastVII': 'BeastⅦ', 'unBeastOlgaMarie': 'U-奥尔加玛丽(UnBeast)',
    'uOlgaMarieFlareCollection': 'U-奥尔加玛丽(Flare)',
    'uOlgaMarieGrandCollection': 'U-奥尔加玛丽(Grand)',
    'uOlgaMarieAquaCollection': 'U-奥尔加玛丽(Aqua)',
    'uOlgaMarieStellarCollection': 'U-奥尔加玛丽(Stellar)',
    'loreGrandCaster': '冠位Caster', 'unknown': '未知',
}


def get_class_cn(cls):
    return CLASS_CN.get(cls, cls)


def class_rank(cls):
    try:
        return CLASS_ORDER.index(cls)
    except ValueError:
        return len(CLASS_ORDER)


# ---------- 4. 特性成员判定 ----------
def _note_for_stages(labels):
    if not labels:
        return None
    return '仅部分形态:' + '、'.join(labels)


def trait_members(trait_key):
    """常规 trait：基础拥有不算部分；仅当基础没有、某形态有时标部分形态。"""
    members = {}
    for cno, sv in SERVANTS.items():
        if trait_key in sv.base_traits:
            members[cno] = None
            continue
        labels = [label for label, tset in sv.stages if trait_key in tset]
        if labels:
            members[cno] = _note_for_stages(labels)
    for cno in MOONCELL_SUPPLEMENT.get(trait_key, []):
        if cno not in members and cno in SERVANTS:
            members[cno] = 'Mooncell补充'
    return members


def combo_members(cond):
    """组合特性：基础满足不标部分；仅部分形态满足才标。"""
    members = {}
    for cno, sv in SERVANTS.items():
        if cond(sv.base_traits):
            members[cno] = None
            continue
        labels = [label for label, tset in sv.stages if cond(tset)]
        if labels:
            members[cno] = _note_for_stages(labels)
    return members


def has(tset, *names):
    return all(n in tset for n in names)


def any_of(tset, *names):
    return any(n in tset for n in names)


# (显示名, kind, trait_key 或 cond, stable_key)
SPECIAL_DEFS = [
    ('兽科从者', 'regular', 'havingAnimalsCharacteristics',
     'havingAnimalsCharacteristics', lambda ts: has(ts, 'havingAnimalsCharacteristics')),
    ('秩序且善', 'combo', None, 'combo:alignmentLawful+alignmentGood',
     lambda ts: has(ts, 'alignmentLawful', 'alignmentGood')),
    ('秩序的女性', 'combo', None, 'combo:alignmentLawful+genderFemale',
     lambda ts: has(ts, 'alignmentLawful', 'genderFemale')),
    ('中立', 'combo', None, 'alignmentNeutral',
     lambda ts: has(ts, 'alignmentNeutral')),
    ('混沌且七骑士', 'combo', None, 'combo:alignmentChaotic+standardClassServant',
     lambda ts: has(ts, 'alignmentChaotic', 'standardClassServant')),
    ('星之力或恶', 'combo', None, 'combo:attributeStar|alignmentEvil',
     lambda ts: any_of(ts, 'attributeStar', 'alignmentEvil')),
    ('秩序', 'combo', None, 'alignmentLawful',
     lambda ts: has(ts, 'alignmentLawful')),
    ('善', 'combo', None, 'alignmentGood',
     lambda ts: has(ts, 'alignmentGood')),
    ('恶', 'combo', None, 'alignmentEvil',
     lambda ts: has(ts, 'alignmentEvil')),
    ('混沌', 'combo', None, 'alignmentChaotic',
     lambda ts: has(ts, 'alignmentChaotic')),
    ('中庸', 'combo', None, 'alignmentBalanced',
     lambda ts: has(ts, 'alignmentBalanced')),
]


def combo_note(name):
    notes = {
        '秩序且善': ['游戏内礼装「检查报告」的羁绊加成对象：〔秩序且善〕特性从者。',
                     '判定条件：同时拥有「秩序」与「善」属性（任一形态）。'],
        '秩序的女性': ['游戏内礼装「献给幸福的新娘」的羁绊加成对象：〔秩序的女性〕特性从者。',
                       '判定条件：同时拥有「秩序」属性和女性性别（任一形态）。'],
        '中立': ['游戏内礼装「記憶の大図書館」(JP)的羁绊加成对象：〔中立〕特性从者。',
                 '判定条件：拥有「中立」属性（任一形态）。'],
        '混沌且七骑士': ['游戏内礼装「カルデアの者」(JP)的羁绊加成对象：〔混沌且七骑士〕特性从者。',
                         '判定条件：同时拥有「混沌」属性和七骑士标准职阶（任一形态）。',
                         '补充：亨利·杰基尔＆海德(#81) 宝具变身后(海德)变为混沌属性，按 Mooncell 计入。'],
        '星之力或恶': ['游戏内礼装「異星の神」(JP)的羁绊加成对象：〔星之力从者〕或〔恶〕特性从者。',
                       '判定条件：拥有「星」属性 或 「恶」属性（任一形态）。'],
        '混沌': ['判定条件：拥有「混沌」属性（任一形态）。'],
        '中庸': ['判定条件：拥有「中庸」属性（任一形态）。'],
    }
    return notes.get(name, [])


# ---------- 5. 构建特性条目 ----------
def make_item(key, cn, en_key, kind, members, aliases=None, notes=None):
    aliases = list(aliases or [])
    notes = list(notes or [])
    # 成员按职阶顺序 → 图鉴编号排序
    def _sort_key(cno):
        sv = SERVANTS.get(cno)
        return (class_rank(sv.className) if sv else len(CLASS_ORDER), cno)

    servants = []
    for cno in sorted(members, key=_sort_key):
        sv = SERVANTS.get(cno)
        if not sv:
            continue
        note = members[cno] or ''
        if note and note not in notes:
            # note 是成员级说明（部分形态/Mooncell），保存在 servant.note
            pass
        servants.append({
            'id': sv.sid,
            'collection_no': cno,
            'name': sv.name,
            'class': sv.className,
            'class_cn': get_class_cn(sv.className),
            'class_rank': class_rank(sv.className),
            'jp_only': sv.region == 'JP',
            'note': note,
        })
    return {
        'key': key,
        'name': cn,
        'aliases': aliases,
        'kind': kind,
        'count': len(servants),
        'jp_only': sum(1 for s in servants if s['jp_only']),
        'servants': servants,
        '_en': en_key,
        '_notes': notes,
        '_uses_mooncell': bool(
            any('Mooncell' in (s.get('note') or '') for s in servants)
            or any('Mooncell' in n for n in notes)
        ),
    }


def build_items():
    items = []
    # 常规 trait
    for t in TRAIT_NAME_CN:
        if t in TRAIT_BLACKLIST or t == 'havingAnimalsCharacteristics':
            continue
        cn, alias = cn_name_for(t)
        members = trait_members(t)
        notes = []
        if t == 'hasCostume':
            notes = [
                '本特性即游戏内礼装「至诚的一针」等羁绊加成对象〔持有灵衣之人〕。',
                '判定合并了基础特性、灵基阶段追加与灵衣追加（部分从者仅特定形态拥有）。',
                '以下从者拥有灵衣但 Atlas API 未标注该特性，按 Mooncell 灵衣一览补充：'
                + '、'.join(f'#{cno} {SERVANTS[cno].name}'
                            for cno in MOONCELL_SUPPLEMENT['hasCostume'] if cno in SERVANTS) + '。',
            ]
        items.append(make_item(t, cn, t, 'regular', members,
                               aliases=[alias] if alias else [], notes=notes))

    # 特殊/组合 trait
    for cn, kind, trait_key, key, cond in SPECIAL_DEFS:
        if kind == 'regular':
            members = trait_members(trait_key)
            disp, alias = cn_name_for(trait_key)
            notes = [
                '本特性即游戏内礼装「来自NFF的爱」等羁绊加成对象〔兽科从者〕。',
                '判定合并了基础特性、灵基阶段追加与灵衣追加（部分从者仅特定形态拥有）。',
            ]
            items.append(make_item(key, disp, trait_key, 'regular', members,
                                   aliases=[alias] if alias else [], notes=notes))
        else:
            members = combo_members(cond)
            for cno in MOONCELL_SUPPLEMENT.get(cn + '_extra', []):
                if cno in SERVANTS and cno not in members:
                    members[cno] = 'Mooncell补充'
            items.append(make_item(key, cn, cn, 'combo', members,
                                   notes=combo_note(cn)))

    # 稳定顺序：显示名（Unicode）→ key；索引/契约都用这个顺序
    items.sort(key=lambda it: (it['name'], it['key']))
    return items


# ---------- 6. MD 渲染 ----------
def build_class_groups(members):
    groups = collections.defaultdict(list)
    for cno in members:
        sv = SERVANTS.get(cno)
        groups[sv.className if sv else 'unknown'].append(cno)
    return groups


def render_md(item):
    cn = item['name']
    key = item['key']
    members = {s['collection_no']: s for s in item['servants']}
    groups = build_class_groups(members)
    total = item['count']
    lines = [f"# 特性：{cn}", ""]
    lines.append(f"> **特性名**: {cn} (`{key}`)")
    if item.get('aliases'):
        lines.append(f"> **别名**: {'、'.join(item['aliases'])}")
    lines.append(f"> **持有该特性的从者数**: {total}")
    if item.get('jp_only'):
        lines.append(f"> 其中 {item['jp_only']} 名为仅日服实装的从者（带 * 标记）")
    lines.append("")
    lines.append("## 特性分布")
    lines.append("")
    lines.append("| 职阶 | 数量 |")
    lines.append("|------|------|")
    for cls in CLASS_ORDER:
        lst = groups.get(cls, [])
        if not lst:
            continue
        pct = f"{len(lst) / total * 100:.1f}%" if total else "0%"
        lines.append(f"| {get_class_cn(cls)} | {len(lst)} ({pct}) |")
    for cls in sorted(groups):
        if cls not in CLASS_ORDER:
            lst = groups[cls]
            lines.append(f"| {get_class_cn(cls)} | {len(lst)} |")
    lines.append("")
    lines.append("## 持有该特性的从者")
    lines.append("")
    for cls in CLASS_ORDER:
        lst = groups.get(cls, [])
        if not lst:
            continue
        lines.append(f"### {get_class_cn(cls)}（{len(lst)}）")
        lines.append("")
        for cno in sorted(lst):
            s = members[cno]
            jp = ' *' if s.get('jp_only') else ''
            note = s.get('note') or ''
            suffix = f' [{note}]' if note else ''
            lines.append(f"- {s['name']}(#{cno}){jp}{suffix}")
        lines.append("")
    for cls in sorted(groups):
        if cls in CLASS_ORDER:
            continue
        lst = groups[cls]
        lines.append(f"### {get_class_cn(cls)}（{len(lst)}）")
        lines.append("")
        for cno in sorted(lst):
            s = members[cno]
            jp = ' *' if s.get('jp_only') else ''
            note = s.get('note') or ''
            suffix = f' [{note}]' if note else ''
            lines.append(f"- {s['name']}(#{cno}){jp}{suffix}")
        lines.append("")
    # 备注
    notes = item.get('_notes') or combo_note(cn)
    if notes:
        lines.append("## 备注")
        lines.append("")
        for n in notes:
            lines.append(f"- {n}")
        lines.append("")
    lines.append("---")
    lines.append("")
    if item.get('_uses_mooncell'):
        lines.append("*数据来源: [Atlas Academy API](https://api.atlasacademy.io) | "
                     "部分数据参考自 [Mooncell](https://fgo.wiki)，遵循 CC BY-NC-SA 4.0 协议 | "
                     "游戏素材版权归 TYPE-MOON / FGO PROJECT 所有*")
    else:
        lines.append("*数据来源: [Atlas Academy API](https://api.atlasacademy.io) | "
                     "游戏素材版权归 TYPE-MOON / FGO PROJECT 所有*")
    lines.append("")
    return "\n".join(lines)


def render_index(items):
    lines = [
        "# FGO 特性统计索引",
        "",
        "> 按职阶分类统计持有各特性的从者（参考 Mooncell 特性页格式）",
        "> 数据来源: 本地 raw/servants + Mooncell 补充（Atlas API 缺失项）",
        f"> 共 {len(items)} 个特性 · 收录 {len(SERVANTS)} 位从者（含 JP 先行与不可获得/NPC）",
        "",
        "## 特性列表",
        "",
    ]
    for it in items:
        lines.append(f"- [[{safe_filename(it['name'])}]]（{it['count']}人）")
    lines += [
        "",
        "---",
        "",
        "*数据来源: [Atlas Academy API](https://api.atlasacademy.io) | "
        "部分数据参考自 [Mooncell](https://fgo.wiki)，遵循 CC BY-NC-SA 4.0 协议 | "
        "游戏素材版权归 TYPE-MOON / FGO PROJECT 所有*",
        "",
    ]
    return "\n".join(lines)


def cn_name_for(trait_key):
    if trait_key in NAME_OVERRIDES:
        ov = NAME_OVERRIDES[trait_key]
        if isinstance(ov, tuple):
            return ov
        return ov, None
    return TRAIT_NAME_CN.get(trait_key, trait_key), None


def safe_filename(cn):
    return cn.replace('/', '_').replace('（', '(').replace('）', ')')


# ---------- 7. 契约 / meta ----------
def write_contract(items):
    now = datetime.now().astimezone().isoformat(timespec='seconds')
    clean_items = {it['key']: {k: v for k, v in it.items() if not k.startswith('_')}
                   for it in items}
    payload = {
        'schema_version': SCHEMA_VERSION,
        'generated_at': now,
        'source': ['raw/servants/CN', 'raw/servants/JP', 'generate.py'],
        'desc': '特性索引 + 每个特性的从者成员/职阶（FGO 特性反向索引）',
        'count': len(clean_items),
        'counts': {
            'traits': len(clean_items),
            'servants': len(SERVANTS),
            'jp_only': sum(1 for sv in SERVANTS.values() if sv.region == 'JP'),
        },
        'items': clean_items,
    }
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = TRAITS_JSON + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    os.replace(tmp, TRAITS_JSON)
    # artifacts_meta
    try:
        with open(META, encoding='utf-8') as f:
            meta = json.load(f)
    except Exception:
        meta = {'schema_version': 1, 'artifacts': {}}
    meta.setdefault('artifacts', {})['traits.json'] = {
        'count': len(items),
        'counts': payload['counts'],
        'generated_at': now,
    }
    meta['generated_at'] = now
    with open(META, 'w', encoding='utf-8') as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    return payload


def main():
    os.makedirs(OUT, exist_ok=True)
    args = sys.argv[1:]
    wanted = set(args)
    items = build_items()

    selected = []
    for it in items:
        if wanted and not (it['name'] in wanted or it['key'] in wanted
                           or any(a in wanted for a in it.get('aliases', []))):
            continue
        selected.append(it)

    for it in selected:
        content = render_md(it)
        fname = safe_filename(f"特性：{it['name']}.md")
        with open(os.path.join(OUT, fname), 'w', encoding='utf-8') as f:
            f.write(content)

    if not wanted:
        # 全量：写 index + 契约
        with open(os.path.join(OUT, 'index.md'), 'w', encoding='utf-8') as f:
            f.write(render_index(items))
        payload = write_contract(items)
        print(f"共生成 {len(selected)} 个特性 MD（总 {len(items)}）；"
              f"契约 traits.json：{payload['count']} 个特性 / {len(SERVANTS)} 位从者")
    else:
        print(f"按参数生成 {len(selected)} 个特性 MD（未重写 index.md / data/traits.json）")


if __name__ == '__main__':
    main()
