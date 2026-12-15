#!/usr/bin/env python3
"""生成 FGO 特攻一览 / 万物特攻 MD 与机器契约 data/tokou.json。

数据源:
- 从者: raw/servants/{CN,JP}/*.json 的 skills / classPassive / appendPassive / noblePhantasms
  （结构化 functions + buffs 解析；不解析 MD 展示文本）
- 礼装: raw/craft-essences/CN/*.json（MD 展示沿用）
- 纹章: entities/command-codes/*.md（MD 展示沿用）
- 万物特攻: overrides/tokou_universal.json 人工名单（必须逐条核对，不自动推断）
"""
from __future__ import annotations

import collections
import glob
import json
import os
import re
from datetime import datetime

FGO_WIKI = os.path.expanduser(os.environ.get('FGO_WIKI', '~/fgo-wiki'))
RAW = os.path.join(FGO_WIKI, 'raw', 'servants')
OUT_DIR = os.path.join(FGO_WIKI, 'entities', 'tokou')
DATA_DIR = os.path.join(FGO_WIKI, 'data')
TRAITS_JSON = os.path.join(DATA_DIR, 'traits.json')
TOKOU_JSON = os.path.join(DATA_DIR, 'tokou.json')
META = os.path.join(DATA_DIR, 'artifacts_meta.json')
UNIVERSAL_JSON = os.path.join(FGO_WIKI, 'overrides', 'tokou_universal.json')
SCHEMA_VERSION = 1

DAMAGE_NP_TOKOU = {
    'damageNpIndividual', 'damageNpIndividualSum',
    'damageNpStateIndividualFix', 'damageNpAndOrCheckIndividuality',
}
DAMAGE_BUFFS = {'upDamage', 'upDamageIndividuality', 'upDamageIndividualityActiveonly'}
CARD_KEYS = {'cardArts', 'faceCard', 'cardQuick', 'cardBuster', 'cardExtra', 'extraAttack'}
STATE_KEYS = {
    'buffCharm', 'buffBurn', 'buffCurse', 'buffPoison', 'buffBound',
    'buffImmobilize', 'buffDefUp', 'buffDeathResistDown', 'skillSeal',
    'buffMentalEffect', 'buffTerrorStunChanceAfterTurn', 'buffNegativeEffect',
    'buffEvade', 'buffConfusion', 'marking', 'burningLove', 'deathThirst',
    'pastAlteration', 'targetCapture', 'weakPointsRevealed', 'likeCount',
}
# 缺失/无名的 target id 人工映射（仅保留已核实项）
TARGET_ID_OVERRIDES = {
    2467: 'weakPointsRevealed',
    2827: 'likeCount',
    2880: 'threatToHumanity',
    10039: 'pastAlteration',
    10047: 'deathThirst',
    10051: 'targetCapture',
    3103: 'notProtectedByBBDubai',
}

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
# 非特性页 / 结构性 / 状态目标的显示名
TARGET_LABELS = {
    'attributeBeast': '兽之力', 'attributeEarth': '地之力', 'attributeHuman': '人之力',
    'attributeSky': '天之力', 'attributeStar': '星之力',
    'classSaber': '剑士', 'classArcher': '弓兵', 'classLancer': '枪兵',
    'classRider': '骑兵', 'classCaster': '魔术师', 'classAssassin': '暗杀者',
    'classBerserker': '狂战士', 'classRuler': '裁定者', 'classAvenger': '复仇者',
    'classAlterEgo': 'Alterego', 'classMoonCancer': 'MoonCancer',
    'classForeigner': '降临者', 'classPretender': 'Pretender',
    'classShielder': '盾兵', 'classBeast': 'Beast',
    'classDemonGodPillar': '魔神柱', 'classUnBeastOlgaMarie': 'U-奥尔加玛丽(UnBeast)',
    'genderMale': '男性', 'genderFemale': '女性',
    'human': '人类', 'servant': '从者', 'shadow': '影从者', 'undead': '死灵',
    'standardClassServant': '七骑士的从者',
    'skyOrEarthServant': '拥有天或地之力的从者',
    'skyOrEarthExceptPseudoAndDemiServant': '拥有天或地之力的从者（除拟似与亚从者）',
    'notProtectedByBBDubai': '非保护对象',
    'weakPointsRevealed': '弱点确定', 'pastAlteration': '过去篡改',
    'deathThirst': '死之渴', 'targetCapture': '目标捕捉',
    'burningLove': '爱炎', 'likeCount': '点赞',
    'buffCharm': '魅惑', 'buffBurn': '灼伤', 'buffCurse': '诅咒',
    'buffPoison': '毒', 'buffBound': '束缚', 'buffImmobilize': '无法行动',
    'buffDefUp': '防御力提升', 'buffDeathResistDown': '即死耐性下降',
    'buffMentalEffect': '精神异常', 'buffTerrorStunChanceAfterTurn': '恐怖',
    'buffNegativeEffect': '弱化状态', 'buffEvade': '回避状态',
    'buffConfusion': '混乱', 'skillSeal': '技能封印', 'marking': '标记',
}
# 多目标组合，如恰好对应特性索引里的组合特性则直接复用
COMBO_TRAIT_KEYS = {
    ('and', frozenset(('alignmentLawful', 'alignmentGood'))):
        'combo:alignmentLawful+alignmentGood',
    ('and', frozenset(('alignmentLawful', 'genderFemale'))):
        'combo:alignmentLawful+genderFemale',
    ('and', frozenset(('alignmentChaotic', 'standardClassServant'))):
        'combo:alignmentChaotic+standardClassServant',
    ('or', frozenset(('attributeStar', 'alignmentEvil'))):
        'combo:attributeStar|alignmentEvil',
}


def _class_rank(cls):
    try:
        return CLASS_ORDER.index(cls)
    except ValueError:
        return len(CLASS_ORDER)


def load_traits():
    try:
        with open(TRAITS_JSON, encoding='utf-8') as f:
            return json.load(f), {}
    except FileNotFoundError:
        raise SystemExit('缺少 data/traits.json：先运行 scripts/gen_trait_stats.py')


def load_raw():
    """CN 优先 / JP 补缺；cno<=0 不收录。返回 cno -> record。"""
    records = {}
    for region in ('CN', 'JP'):
        for fn in glob.glob(os.path.join(RAW, region, '*.json')):
            try:
                with open(fn, encoding='utf-8') as f:
                    d = json.load(f)
                cno = int(d.get('collectionNo') or 0)
            except Exception:
                continue
            if cno <= 0:
                continue
            if cno in records and region == 'JP':
                continue
            rec = dict(d)
            rec['_sid'] = str(d.get('id') or os.path.splitext(os.path.basename(fn))[0])
            rec['_region'] = region
            records[cno] = rec
    return records


def skill_sets(data):
    """当前技能：多模组全部保留，否则每个 num 取 priority 最高。"""
    skills = data.get('skills') or []
    by_num = collections.defaultdict(list)
    for sk in skills:
        by_num[sk.get('num', 0)].append(sk)
    if not by_num:
        return []
    nums = sorted(by_num)
    counts = {len(by_num[n]) for n in nums}
    is_multi = len(counts) == 1 and next(iter(counts)) >= 2
    if is_multi:
        for n in nums:
            vers = sorted(by_num[n], key=lambda s: s.get('priority', 0))
            if any(v.get('condQuestId') for v in vers[1:]):
                is_multi = False
                break
    if is_multi:
        return [s for n in nums for s in sorted(by_num[n], key=lambda x: x.get('priority', 0))]
    return [max(by_num[n], key=lambda s: s.get('priority', 0)) for n in nums]


def np_sets(data):
    """当前宝具：同 num 取 priority 最高；多 num / 形态切换（不同名）保留。"""
    nps = data.get('noblePhantasms') or []
    if not nps:
        return []
    filtered = [n for n in nps if n.get('name') != '？？？'] or nps
    by_num = collections.defaultdict(list)
    for n in filtered:
        by_num[n.get('num', 1)].append(n)
    result = []
    for num, arr in sorted(by_num.items()):
        names = {str(n.get('name') or '') for n in arr}
        if len(names) > 1 and all(not n.get('condQuestId') for n in arr):
            # 形态切换宝具：每个名字取 priority 最高版本
            best_by_name = {}
            for n in arr:
                nm = str(n.get('name') or '')
                if nm not in best_by_name or n.get('priority', 0) > best_by_name[nm].get('priority', 0):
                    best_by_name[nm] = n
            result.extend(best_by_name.values())
        else:
            result.append(max(arr, key=lambda n: n.get('priority', 0)))
    result.sort(key=lambda n: (n.get('num', 1), n.get('priority', 0)))
    return result


def load_target_maps(records):
    """target id -> key；state/trait 分类。"""
    id_tval = collections.defaultdict(set)
    id_trait = collections.defaultdict(set)
    id_val = collections.defaultdict(set)
    for rec in records.values():
        for bucket in ('traits', 'traitAdd'):
            for t in rec.get(bucket) or []:
                if isinstance(t, dict) and t.get('id') is not None and t.get('name'):
                    id_trait[int(t['id'])].add(t['name'])
        ind = ((rec.get('ascensionAdd') or {}).get('individuality') or {})
        for v in list((ind.get('ascension') or {}).values()) + list((ind.get('costume') or {}).values()):
            for t in v or []:
                if isinstance(t, dict) and t.get('id') is not None and t.get('name'):
                    id_trait[int(t['id'])].add(t['name'])
        for bucket in ('skills', 'noblePhantasms', 'classPassive', 'appendPassive'):
            for it in rec.get(bucket) or []:
                for fn in it.get('functions') or []:
                    for b in fn.get('buffs') or []:
                        for bucket_name, arr in (('tval', b.get('tvals') or []),
                                                 ('tval', b.get('ckOpIndv') or []),
                                                 ('val', b.get('vals') or [])):
                            for x in arr:
                                if isinstance(x, dict) and x.get('id') is not None and x.get('name'):
                                    (id_tval if bucket_name == 'tval' else id_val)[int(x['id'])].add(x['name'])
    mapping = {tid: key for tid, key in TARGET_ID_OVERRIDES.items()}
    for tid in set(id_tval) | set(id_trait) | set(id_val):
        if tid in mapping:
            continue
        for bucket in (id_tval, id_trait, id_val):
            names = sorted(n for n in bucket.get(tid, ()) if n != 'unknown')
            if names:
                mapping[tid] = names[0]
                break
    return mapping


def label_for_key(key, trait_items):
    if key in trait_items:
        return trait_items[key]['name']
    if key in TARGET_LABELS:
        return TARGET_LABELS[key]
    # 最后兜底
    return key


def raw_membership(records):
    """raw 条件 key -> {cno: note}；与特性脚本同口径（任一形态、基础不标部分）。"""
    out = collections.defaultdict(dict)
    for cno, rec in records.items():
        base = set()
        for t in rec.get('traits') or []:
            if isinstance(t, dict) and t.get('name'):
                base.add(t['name'])
        for ta in rec.get('traitAdd') or []:
            for t in ta.get('trait') or []:
                if isinstance(t, dict) and t.get('name'):
                    base.add(t['name'])
        stages = []
        ind = ((rec.get('ascensionAdd') or {}).get('individuality') or {})
        asc = ind.get('ascension') or {}
        for k in sorted(asc.keys(), key=lambda x: int(x) if str(x).isdigit() else x):
            stage_name = f"第{int(k) + 1}阶段" if str(k).isdigit() else str(k)
            stages.append((stage_name, {t['name'] for t in (asc[k] or [])
                                        if isinstance(t, dict) and t.get('name')}))
        for cid, lst in (ind.get('costume') or {}).items():
            stages.append((f"灵衣{cid}", {t['name'] for t in (lst or [])
                                         if isinstance(t, dict) and t.get('name')}))
        allkeys = set(base)
        for _, s in stages:
            allkeys |= s
        for k in allkeys:
            if k in base:
                out[k][cno] = None
            else:
                labels = [label for label, s in stages if k in s]
                out[k][cno] = '仅部分形态:' + '、'.join(labels)
    return out


def members_for_key(key, trait_items, raw_members):
    if key in STATE_KEYS:
        return {}
    if key in trait_items:
        it = trait_items[key]
        return {s['collection_no']: (s.get('note') or None) for s in it['servants']}
    return dict(raw_members.get(key, {}))


def combine_members(maps, mode):
    if not maps:
        return {}
    if mode == 'and':
        result = dict(maps[0])
        for m in maps[1:]:
            result = {cno: note for cno, note in result.items() if cno in m}
            for cno in result:
                if not result[cno]:
                    result[cno] = m.get(cno)
        return result
    result = {}
    for m in maps:
        for cno, note in m.items():
            if cno not in result or (note and not result[cno]):
                result[cno] = note
    return result


def extract_bracket_label(text):
    chunks = [c.strip() for c in re.findall(r'〔([^〕]+)〕', text or '') if c.strip()]
    if len(chunks) == 1 and not re.search(r'[\u3040-\u30ff]', chunks[0]):
        return chunks[0]
    return ''


def target_group_for_effect(effect, id_to_key, trait_items, group_specs):
    """把一次效果的 target ids 归一成 group key + label。"""
    ids = []
    for tid in effect['ids']:
        if isinstance(tid, int) and tid > 0 and tid not in ids:
            ids.append(tid)
    if not ids:
        return None
    keys = []
    for tid in ids:
        key = id_to_key.get(tid)
        if not key:
            key = f'id:{tid}'
        if key not in keys:
            keys.append(key)
    keys_sorted = tuple(sorted(keys))
    mode = effect.get('mode', 'or')
    detail = effect.get('detail_text') or ''
    if len(keys_sorted) == 1:
        key = keys_sorted[0]
        group_key = key
        label = label_for_key(key, trait_items)
        combo_trait_key = key if key in trait_items else None
    else:
        combo_trait_key = COMBO_TRAIT_KEYS.get((mode, frozenset(keys_sorted)))
        if combo_trait_key and combo_trait_key in trait_items:
            group_key = combo_trait_key
            label = trait_items[combo_trait_key]['name']
        else:
            combo_trait_key = None
            group_key = ('combo:' + ('+' if mode == 'and' else '|').join(keys_sorted))
            label = extract_bracket_label(detail)
            if not label:
                label = ('且' if mode == 'and' else '或').join(
                    label_for_key(k, trait_items) for k in keys_sorted)
    spec = {
        'keys': keys_sorted, 'mode': mode, 'label': label,
        'detail': detail, 'combo_trait_key': combo_trait_key,
    }
    old = group_specs.get(group_key)
    if old is None:
        group_specs[group_key] = spec
    else:
        # 同 key 多次出现：保留已确定的 label（优先非 key 原文）
        if old.get('label') == group_key and label != group_key:
            old['label'] = label
    return group_key


def extract_item_effects(bucket, item):
    """返回 [(ids, mode, detail_text)]。"""
    out = []
    detail = item.get('detail') or ''
    if bucket == 'noblePhantasms':
        for fn in item.get('functions') or []:
            if fn.get('funcType') not in DAMAGE_NP_TOKOU or '特攻' not in detail:
                continue
            sv = (fn.get('svals') or [{}])[0]
            ids = list(sv.get('TargetList') or [])
            if not ids and isinstance(sv.get('Target'), int):
                ids = [sv['Target']]
            ids = [int(x) for x in ids if isinstance(x, int) and x > 0]
            if ids:
                out.append({'ids': ids, 'mode': 'or', 'detail_text': detail})
    for fn in item.get('functions') or []:
        for b in fn.get('buffs') or []:
            if b.get('type') not in DAMAGE_BUFFS:
                continue
            ids = []
            for x in (b.get('tvals') or []) + (b.get('ckOpIndv') or []):
                if isinstance(x, dict) and isinstance(x.get('id'), int) and x.get('id') > 0:
                    ids.append(x['id'])
            if not ids:
                continue
            # 排除纯指令卡/普攻性能类 upDamage
            # （key 在后续解析，先按 tval 名判断）
            names = {x.get('name') for x in (b.get('tvals') or []) + (b.get('ckOpIndv') or []) if isinstance(x, dict)}
            if names and names <= CARD_KEYS:
                continue
            mode = 'and' if (b.get('script') or {}).get('checkIndvType') == 1 else 'or'
            detail_text = b.get('detail') or ''
            out.append({'ids': ids, 'mode': mode, 'detail_text': detail_text})
    return out


def build_target_record(group_key, spec, trait_items, raw_members, records):
    keys = spec['keys']
    mode = spec['mode']
    combo_trait_key = spec.get('combo_trait_key')
    label = spec['label']
    if combo_trait_key and combo_trait_key in trait_items:
        kind = 'trait'
        members = members_for_key(combo_trait_key, trait_items, raw_members)
    else:
        kinds = []
        for k in keys:
            if k in trait_items:
                kinds.append('trait')
            elif k in STATE_KEYS:
                kinds.append('state')
            elif k.startswith('id:'):
                kinds.append('unknown')
            elif k in raw_members:
                kinds.append('condition')
            else:
                kinds.append('condition' if k in TARGET_LABELS else 'unknown')
        if 'state' in kinds:
            kind = 'state'
            members = {}
        elif 'unknown' in kinds:
            kind = 'unknown'
            members = {}
        elif len(keys) == 1 and kinds and kinds[0] == 'trait':
            kind = 'trait'
            members = members_for_key(keys[0], trait_items, raw_members)
        else:
            # 组合条件：按 raw 条件集合做 AND/OR
            kind = 'condition'
            maps = [members_for_key(k, trait_items, raw_members) for k in keys]
            members = combine_members(maps, mode)
        # label 如果出现 id: 则用原文
        if not label or label in keys:
            label = label_for_key(keys[0] if len(keys) == 1 else keys[0], trait_items)
    servants = []
    for cno in sorted(members, key=lambda c: (_class_rank(records[c]['className']) if c in records else 999, c)):
        rec = records.get(cno)
        if not rec:
            continue
        servants.append({
            'id': rec['_sid'],
            'collection_no': cno,
            'name': rec.get('name', ''),
            'class': rec.get('className', ''),
            'class_cn': CLASS_CN.get(rec.get('className', ''), rec.get('className', '')),
            'class_rank': _class_rank(rec.get('className', '')),
            'jp_only': rec.get('_region') == 'JP',
            'note': members[cno] or '',
        })
    if kind == 'state':
        note = '状态特攻；无固定从者列表'
    elif kind == 'unknown':
        note = '目标未核实；无固定从者列表'
    elif kind == 'condition' and not servants:
        note = '条件目标；暂无可对应从者名单'
    else:
        note = ''
    return {
        'key': group_key, 'name': label, 'kind': kind,
        'count': len(servants), 'servants': servants, 'note': note,
    }


def build_servant_data(records, trait_items, raw_members, id_to_key):
    group_specs = {}
    items = {}
    for cno in sorted(records):
        rec = records[cno]
        attacks = []
        seen_attacks = set()
        all_groups = []
        item_lists = [
            ('skills', skill_sets(rec)),
            ('classPassive', rec.get('classPassive') or []),
            ('appendPassive', rec.get('appendPassive') or []),
            ('noblePhantasms', np_sets(rec)),
        ]
        for bucket, items_list in item_lists:
            for it in items_list:
                groups = []
                for eff in extract_item_effects(bucket, it):
                    g = target_group_for_effect(eff, id_to_key, trait_items, group_specs)
                    if g and g not in groups:
                        groups.append(g)
                if not groups:
                    continue
                source = 'np' if bucket == 'noblePhantasms' else 'skill'
                title = str(it.get('name') or '')
                sig = (source, title, tuple(groups))
                if sig in seen_attacks:
                    continue
                seen_attacks.add(sig)
                attacks.append({'source': source, 'title': title, 'target_groups': groups})
                for g in groups:
                    if g not in all_groups:
                        all_groups.append(g)
        if not attacks:
            continue
        cls = rec.get('className', '')
        items[rec['_sid']] = {
            'id': rec['_sid'],
            'name': str(rec.get('name') or ''),
            'name_jp': str(rec.get('originalName') or rec.get('name') or ''),
            'collection_no': cno,
            'class': cls,
            'class_cn': CLASS_CN.get(cls, cls),
            'class_rank': _class_rank(cls),
            'jp_only': rec.get('_region') == 'JP',
            'multiple': len(set(all_groups)) >= 2,
            'universal': False,
            'universal_states': [],
            'universal_note': '',
            'attacks': attacks,
            'target_groups': all_groups,
        }
    targets = {}
    for gkey in sorted(group_specs):
        targets[gkey] = build_target_record(gkey, group_specs[gkey], trait_items,
                                            raw_members, records)
    return items, targets


def load_universal_override(items, targets):
    entries = []
    if os.path.exists(UNIVERSAL_JSON):
        with open(UNIVERSAL_JSON, encoding='utf-8') as f:
            data = json.load(f)
        if data.get('schema_version') != SCHEMA_VERSION:
            raise SystemExit(f'overrides/tokou_universal.json schema_version 必须为 {SCHEMA_VERSION}')
        entries = data.get('entries') or []
    for ent in entries:
        sid = str(ent.get('servant_id') or '')
        item = items.get(sid)
        if not item:
            raise SystemExit(f'万物特攻名单中的从者不存在或没有特攻：{sid}')
        state_keys = list(ent.get('state_keys') or [])
        if not state_keys:
            raise SystemExit(f'万物特攻名单缺少 state_keys：{sid}')
        for k in state_keys:
            if k not in item['target_groups']:
                raise SystemExit(f'{sid} 没有特攻目标 {k}')
            if targets.get(k, {}).get('kind') != 'state':
                raise SystemExit(f'{sid} 的目标 {k} 不是状态目标')
        # 必须有来源：见 attacks 至少一处包含该状态 key
        for k in state_keys:
            if not any(k in a['target_groups'] for a in item['attacks']):
                raise SystemExit(f'{sid} 的 state target {k} 缺少技能/宝具来源')
        item['universal'] = True
        item['universal_states'] = state_keys
        item['universal_note'] = str(ent.get('note') or '')
    return entries


def state_sources(item, state_key):
    """状态 key -> [(source, title)]。"""
    out = []
    for a in item['attacks']:
        if state_key in a['target_groups']:
            out.append((a['source'], a['title']))
    return out


def render_md(items, targets, ce_rows, cc_rows):
    rows = sorted(items.values(), key=lambda x: x['collection_no'])
    cn_n = sum(1 for x in rows if not x['jp_only'])
    jp_n = sum(1 for x in rows if x['jp_only'])
    universal_n = sum(1 for x in rows if x['universal'])
    multiple_n = sum(1 for x in rows if x['multiple'])
    L = [
        '# FGO 特攻一览',
        '',
        '> 统计范围：从者（技能/职阶技能/宝具）、概念礼装、指令纹章',
        '> 从者口径：当前版本技能 + 职阶技能 + 宝具的结构化 functions；不解析展示文本；旧强化版本不计入',
        '> 数据来源：本地 raw/servants + entities/command-codes + 人工核对的万物特攻名单',
        '',
        '## 统计概览',
        '',
        '| 类别 | 数量 |',
        '|------|------|',
        f'| 特攻从者 | {len(rows)}（CN {cn_n} + JP-only {jp_n}） |',
        f'| 其中 万物特攻 | {universal_n} |',
        f'| 其中 多重特攻 | {multiple_n} |',
        f'| 特攻礼装 | {len(ce_rows)} |',
        f'| 特攻纹章 | {len(cc_rows)} |',
        '',
        '> 标注：`*` = JP 先行（仅日服实装）；`万物特攻` 只认 `overrides/tokou_universal.json`；'
        '`多重特攻` = 2 个及以上不同目标组，具体见 `data/tokou.json`。',
        '',
        '## 一、从者特攻',
        '',
        f'共 {len(rows)} 名从者拥有特攻（技能/职阶技能/宝具）。',
        '',
    ]
    for item in rows:
        jp = ' *' if item['jp_only'] else ''
        L.append(f"### #{item['collection_no']} {item['name']}{jp}")
        L.append('')
        tags = []
        if item['universal']:
            tags.append('万物特攻')
        if item['multiple']:
            tags.append('多重特攻')
        if tags:
            L.append('- 标签：' + '、'.join(tags))
        for a in item['attacks']:
            src = '宝具' if a['source'] == 'np' else '技能'
            labels = [targets[g]['name'] for g in a['target_groups']]
            L.append(f"- {src}「{a['title']}」：" + '、'.join(f'〔{t}〕' for t in labels))
        L.append('')
    # CE / 纹章部分沿用原逻辑
    L += ['## 二、礼装特攻', '', f'共 {len(ce_rows)} 张礼装拥有特攻效果。', '',
          '| 图鉴编号 | 名称 | 特攻目标 |', '|----------|------|----------|']
    for cno, name, targets_ in ce_rows:
        L.append(f'| {cno} | {name} | {"、".join("〔" + t + "〕" for t in targets_)} |')
    L += ['', '## 三、纹章特攻', '', f'共 {len(cc_rows)} 枚纹章拥有特攻效果。', '',
          '| ID | 名称 | 特攻目标 |', '|----|------|----------|']
    for cid, name, targets_ in cc_rows:
        L.append(f'| {cid} | {name} | {"、".join("〔" + t + "〕" for t in targets_)} |')
    L += ['', '---', '',
          '*数据来源: [Atlas Academy API](https://api.atlasacademy.io) | '
          '部分数据参考自 [Mooncell](https://fgo.wiki)，遵循 CC BY-NC-SA 4.0 协议 | '
          '游戏素材版权归 TYPE-MOON / FGO PROJECT 所有*', '']
    return '\n'.join(L)


def render_universal_md(items, targets, entries):
    rows = sorted((x for x in items.values() if x['universal']),
                  key=lambda x: x['collection_no'])
    L = [
        '# 万物特攻',
        '',
        '> 特殊分类：自身技能/宝具可对任意敌人附加状态后，吃到该状态特攻。',
        '> 名单由 `overrides/tokou_universal.json` 人工核对，不自动推断；生成物不手改。',
        f'> 共 {len(rows)} 位从者。',
        '',
    ]
    for item in rows:
        jp = ' *' if item['jp_only'] else ''
        L.append(f"### {item['name']}（{item['class_cn']}）#{item['collection_no']}{jp}")
        L.append('')
        parts = []
        for state_key in item.get('universal_states') or []:
            label = targets.get(state_key, {}).get('name', state_key)
            srcs = state_sources(item, state_key)
            if srcs:
                src_text = '、'.join(f"{'宝具' if s == 'np' else '技能'}「{t}」" for s, t in srcs)
                parts.append(f"〔{label}〕（{src_text}）")
            else:
                parts.append(f'〔{label}〕')
        L.append('- 目标：' + '、'.join(parts))
        note = item.get('universal_note') or ''
        if note:
            L.append(f'- 备注：{note}')
        L.append('')
    L += ['---', '',
          '*数据来源: [Atlas Academy API](https://api.atlasacademy.io) | '
          '游戏素材版权归 TYPE-MOON / FGO PROJECT 所有*', '']
    return '\n'.join(L)


def scan_ce_rows():
    ce_rows = []
    ce_pat = re.compile(r'〔([^〕]+)〕')
    for fn in glob.glob(os.path.join(FGO_WIKI, 'raw/craft-essences', 'CN', '*.json')):
        with open(fn, encoding='utf-8') as f:
            d = json.load(f)
        targets = set()
        for sk in d.get('skills', []):
            detail = sk.get('detail', '') or ''
            if '特攻' not in detail:
                continue
            for m in ce_pat.finditer(detail):
                tail = detail[m.end():m.end() + 20]
                if '特攻' in tail:
                    targets.add(m.group(1).strip())
        if targets:
            ce_rows.append((d.get('collectionNo'), d.get('name', ''), sorted(targets)))
    return ce_rows


def scan_cc_rows():
    cc_rows = []
    cc_pat = re.compile(r'〔([^〕]+)〕')
    for fn in glob.glob(os.path.join(FGO_WIKI, 'entities/command-codes', '*.md')):
        with open(fn, encoding='utf-8') as f:
            content = f.read()
        if '特攻' not in content:
            continue
        m_id = re.search(r'\*\*ID\*\*: (\d+)', content)
        m_name = re.search(r'^# (.+)$', content, re.M)
        targets = set()
        for m in cc_pat.finditer(content):
            tail = content[m.end():m.end() + 20]
            if '特攻' in tail:
                targets.add(m.group(1).strip())
        if targets:
            cc_rows.append((m_id.group(1) if m_id else '?',
                            m_name.group(1).strip() if m_name else '?', sorted(targets)))
    return cc_rows


def write_contract(items, targets):
    now = datetime.now().astimezone().isoformat(timespec='seconds')
    rows = list(items.values())
    payload = {
        'schema_version': SCHEMA_VERSION,
        'generated_at': now,
        'source': ['raw/servants/CN', 'raw/servants/JP',
                   'data/traits.json', 'overrides/tokou_universal.json'],
        'desc': '特攻从者 + 技能/宝具来源 + 目标集合',
        'count': len(rows),
        'counts': {
            'servants': len(rows),
            'cn': sum(1 for x in rows if not x['jp_only']),
            'jp_only': sum(1 for x in rows if x['jp_only']),
            'multiple': sum(1 for x in rows if x['multiple']),
            'universal': sum(1 for x in rows if x['universal']),
            'targets': len(targets),
        },
        'items': {x['id']: x for x in sorted(rows, key=lambda x: x['collection_no'])},
        'targets': targets,
    }
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = TOKOU_JSON + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    os.replace(tmp, TOKOU_JSON)
    try:
        with open(META, encoding='utf-8') as f:
            meta = json.load(f)
    except Exception:
        meta = {'schema_version': 1, 'artifacts': {}}
    meta.setdefault('artifacts', {})['tokou.json'] = {
        'count': len(rows), 'counts': payload['counts'], 'generated_at': now,
    }
    meta['generated_at'] = now
    with open(META, 'w', encoding='utf-8') as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    return payload


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    traits_payload, _ = load_traits()
    trait_items = traits_payload.get('items') or {}
    records = load_raw()
    id_to_key = load_target_maps(records)
    raw_members = raw_membership(records)
    items, targets = build_servant_data(records, trait_items, raw_members, id_to_key)
    load_universal_override(items, targets)
    ce_rows = scan_ce_rows()
    cc_rows = scan_cc_rows()
    # 契约里重新计算 targets.count（universal 不影响）
    with open(os.path.join(OUT_DIR, '特攻一览.md'), 'w', encoding='utf-8') as f:
        f.write(render_md(items, targets, ce_rows, cc_rows))
    with open(os.path.join(OUT_DIR, '万物特攻.md'), 'w', encoding='utf-8') as f:
        f.write(render_universal_md(items, targets, []))
    payload = write_contract(items, targets)
    print(f"特攻从者 {payload['count']} 位；"
          f"万物 {payload['counts']['universal']} / 多重 {payload['counts']['multiple']}；"
          f"目标组 {payload['counts']['targets']}；礼装 {len(ce_rows)} / 纹章 {len(cc_rows)}")
    # 简单自检：缺 label / 未映射 id 提示
    missing_labels = [k for k in targets if targets[k]['name'] == k]
    if missing_labels:
        print('警告：以下 target 缺中文显示名，需补 TARGET_LABELS：', missing_labels)


if __name__ == '__main__':
    main()
