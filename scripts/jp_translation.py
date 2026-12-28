#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""日服先行从者的中文试译基础设施。

职责：
- 从 raw/servants 的 CN/JP 官方配对建立翻译记忆（TM）和术语表；
- 读取人工覆盖 overrides/jp_servant_translations.json；
- 读取生成的缓存 data/jp_translation_cache.json；
- 提供稳定的字段 key / 原文 hash / 文本翻译解析；
- 提供翻译结构校验，避免数值、括号和分隔符被翻译破坏。

不修改 raw；不直接写 MD / servant_cards.json。调用方：
- scripts/gen_jp_translations.py（生成缓存）
- scripts/gen_canonical_servants.py + scripts/canonical_v2.py（canonical MD）
- scripts/gen_servant_cards.py + scripts/servant_card_parser.py（CN_TL 投影）
"""
from __future__ import annotations

import copy
import glob
import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from pathlib import Path

WIKI = Path(os.path.abspath(
    os.path.expanduser(os.environ.get("FGO_WIKI") or
                       str(Path(__file__).resolve().parent.parent))))
MANUAL_PATH = WIKI / "overrides" / "jp_servant_translations.json"
CACHE_PATH = WIKI / "data" / "jp_translation_cache.json"
TRAIT_TRANSLATIONS = WIKI / "data" / "trait_translations.json"
RAW = WIKI / "raw" / "servants"
SCHEMA_VERSION = 1

NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
TOKEN_RE = re.compile(r"\{\{[^{}]*\}\}|\d+(?:\.\d+)?")
SEP_SPLIT_RE = re.compile(r"(\s*[＆&＋+]\s*)")
KANA_RE = re.compile(r"[\u3040-\u309f\u30a0-\u30fa\u30fe-\u30ff]")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
RANK_TAIL_RE = re.compile(r"\s+(EX|[A-EＡ-Ｅ]\+{0,2}|-|－)\s*$")

# 常用游戏术语；作为 AI 提示词和 TM 之外的固定锚点
EXTRA_GLOSSARY = {
    "サーヴァント": "从者",
    "マスター": "御主",
    "宝具": "宝具",
    "スキル": "技能",
    "クラス": "职阶",
    "通常攻撃": "普通攻击",
    "クリティカル": "暴击",
    "クリティカル威力": "暴击威力",
    "ターン": "回合",
    "回": "次",
    "アーツ": "技",
    "バスター": "力",
    "クイック": "迅",
    "アーツカード": "技指令卡",
    "バスターカード": "力指令卡",
    "クイックカード": "迅指令卡",
    "Extra Attack": "额外攻击",
    "NP": "宝具值",
    "HP": "生命值",
    "弱体": "弱化",
    "強化": "强化",
    "無敵": "无敌",
    "無敵貫通": "无敌贯通",
    "必中": "必中",
    "回避": "回避",
    "付与": "付与",
    "確率": "概率",
    "デメリット": "负面效果",
    "オーバーチャージ": "过量充能",
    "チャージ段階": "充能阶段",
    "スター": "暴击星",
    "精神異常": "精神异常",
    "即死": "即死",
}


def sha(text: str) -> str:
    return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()[:20]


def _json_load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _json_dump(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def raw_path(sid: str, region: str) -> Path:
    return RAW / region / f"{sid}.json"


def load_raw(sid: str, region: str) -> dict:
    return _json_load(raw_path(sid, region), {})


def jp_only_ids() -> list[str]:
    """raw JP 存在、raw CN 不存在、图鉴编号>0 的从者。"""
    ids = []
    for p in glob.glob(str(RAW / "JP" / "*.json")):
        sid = Path(p).stem
        if raw_path(sid, "CN").exists():
            continue
        d = _json_load(Path(p), {})
        if int(d.get("collectionNo") or 0) > 0:
            ids.append(sid)
    return sorted(ids, key=lambda x: int(x) if x.isdigit() else 0)


def _field_pairs_for_raw(d: dict):
    """产出 (字段 key, 文本)。key 使用 raw 稳定 ID，避免译文错位。"""
    out = []
    if isinstance(d.get("name"), str) and d.get("name").strip():
        out.append(("servant:name", d["name"].strip()))
    seen = set()

    def add(key, text):
        if key in seen:
            return
        text = str(text or "").strip()
        if not text:
            return
        seen.add(key)
        out.append((key, text))

    for sk in d.get("skills") or []:
        sid = str(sk.get("id") or "")
        if not sid:
            continue
        add(f"skills:{sid}:name", sk.get("name") or "")
        add(f"skills:{sid}:detail", sk.get("detail") or sk.get("unmodifiedDetail") or "")
    for np in d.get("noblePhantasms") or []:
        nid = str(np.get("id") or "")
        if not nid:
            continue
        add(f"nps:{nid}:name", np.get("name") or "")
        add(f"nps:{nid}:detail", np.get("detail") or np.get("unmodifiedDetail") or "")
    for cp in d.get("classPassive") or []:
        cid = str(cp.get("id") or "")
        if not cid:
            continue
        add(f"classPassive:{cid}:name", cp.get("name") or "")
        add(f"classPassive:{cid}:detail", cp.get("detail") or cp.get("unmodifiedDetail") or "")
    for ap in d.get("appendPassive") or []:
        sk = ap.get("skill") or {}
        aid = str(sk.get("id") or "")
        if not aid:
            continue
        add(f"appendPassive:{aid}:name", sk.get("name") or "")
        add(f"appendPassive:{aid}:detail", sk.get("detail") or sk.get("unmodifiedDetail") or "")
    return out


def field_keys(jp_data: dict) -> list[str]:
    return [k for k, _ in _field_pairs_for_raw(jp_data)]


def lookup_key(kind: str) -> str:
    """字段 key 的类别名（name/detail）。"""
    if kind == "servant:name" or kind.endswith(":name"):
        return "name"
    return "detail"


def _norm_key(text: str) -> str:
    s = str(text or "").strip()
    s = TOKEN_RE.sub("#", s)
    s = s.replace("（", "(").replace("）", ")")
    s = re.sub(r"\s+", "", s)
    return s


def _cn_template(cn: str):
    """把 CN 文本里的数字/{{...}} 占位符替换为哨兵，保留其余格式。"""
    tokens = TOKEN_RE.findall(cn or "")
    if not tokens:
        return cn or "", 0
    pieces = TOKEN_RE.split(cn or "")
    out = []
    for i, piece in enumerate(pieces):
        out.append(piece)
        if i < len(tokens):
            out.append("\x00")
    return "".join(out), len(tokens)


def _apply_template(template: str, jp: str):
    tokens = TOKEN_RE.findall(jp or "")
    need = template.count("\x00")
    if need != len(tokens):
        return None
    it = iter(tokens)
    return re.sub("\x00", lambda _m: next(it), template)


def split_detail(text: str):
    parts = SEP_SPLIT_RE.split(text or "")
    segs = parts[0::2]
    seps = parts[1::2]
    return segs, seps


def validate_translation(jp: str, cn: str, is_name: bool = False) -> list[str]:
    """检查译文是否保留数值/占位符/分隔符/换行。返回错误列表。"""
    errs = []
    cn = str(cn or "").strip()
    if not cn:
        return ["empty translation"]
    jp_tokens = TOKEN_RE.findall(jp or "")
    cn_tokens = TOKEN_RE.findall(cn)
    jp_ph = [t for t in jp_tokens if t.startswith("{{")]
    cn_ph = [t for t in cn_tokens if t.startswith("{{")]
    if jp_ph != cn_ph:
        errs.append("placeholder mismatch")
    jp_nums = [t for t in jp_tokens if not t.startswith("{{")]
    cn_nums = [t for t in cn_tokens if not t.startswith("{{")]
    if jp_nums != cn_nums:
        errs.append("number value/order mismatch")
    for ch in ("〔", "〕", "<", ">"):
        if (jp or "").count(ch) != cn.count(ch):
            errs.append(f"bracket {ch} mismatch")
    for ch in ("＆", "＋", "+"):
        if (jp or "").count(ch) != cn.count(ch):
            errs.append(f"separator {ch} mismatch")
    if (jp or "").count("\n") != cn.count("\n"):
        errs.append("newline mismatch")
    if is_name:
        m = RANK_TAIL_RE.search(jp or "")
        if m and m.group(1) not in cn:
            errs.append("rank suffix lost")
    # 描述里不应残留日文假名；名字也尽量不允许（专名可人工覆盖）
    if KANA_RE.search(cn):
        errs.append("kana remains")
    return errs


class TM:
    """从官方 CN/JP raw 对构建的翻译记忆。"""

    def __init__(self, wiki: Path | None = None):
        self.wiki = Path(wiki or WIKI)
        self.name: dict[str, Counter] = defaultdict(Counter)
        self.detail: dict[str, Counter] = defaultdict(Counter)   # key -> Counter[(template,num_count)]
        self.clause: dict[str, Counter] = defaultdict(Counter)
        self.ambiguous_names = 0
        self.ambiguous_details = 0
        self._build()

    def _build(self) -> None:
        cn_map, jp_map = {}, {}
        for p in glob.glob(str(self.wiki / "raw" / "servants" / "CN" / "*.json")):
            try:
                cn_map[Path(p).stem] = json.loads(Path(p).read_text(encoding="utf-8"))
            except Exception:
                pass
        for p in glob.glob(str(self.wiki / "raw" / "servants" / "JP" / "*.json")):
            try:
                jp_map[Path(p).stem] = json.loads(Path(p).read_text(encoding="utf-8"))
            except Exception:
                pass
        for sid in sorted(set(cn_map) & set(jp_map),
                          key=lambda x: int(x) if x.isdigit() else 0):
            c, j = cn_map[sid], jp_map[sid]
            # 从者名
            if c.get("name") and j.get("name"):
                self._add_name(j["name"], c["name"])
            pairs = []
            # skills by id
            cm = {str(x.get("id")): x for x in (c.get("skills") or []) if x.get("id")}
            jm = {str(x.get("id")): x for x in (j.get("skills") or []) if x.get("id")}
            for k in set(cm) & set(jm):
                pairs.append((jm[k], cm[k]))
            # nps by id
            cm = {str(x.get("id")): x for x in (c.get("noblePhantasms") or []) if x.get("id")}
            jm = {str(x.get("id")): x for x in (j.get("noblePhantasms") or []) if x.get("id")}
            for k in set(cm) & set(jm):
                pairs.append((jm[k], cm[k]))
            # classPassive by id
            cm = {str(x.get("id")): x for x in (c.get("classPassive") or []) if x.get("id")}
            jm = {str(x.get("id")): x for x in (j.get("classPassive") or []) if x.get("id")}
            for k in set(cm) & set(jm):
                pairs.append((jm[k], cm[k]))
            # appendPassive by nested skill id
            def _app(d):
                out = {}
                for a in d.get("appendPassive") or []:
                    sk = a.get("skill") or {}
                    if sk.get("id"):
                        out[str(sk["id"])] = sk
                return out
            cm, jm = _app(c), _app(j)
            for k in set(cm) & set(jm):
                pairs.append((jm[k], cm[k]))
            for jp_obj, cn_obj in pairs:
                if jp_obj.get("name") and cn_obj.get("name"):
                    self._add_name(jp_obj["name"], cn_obj["name"])
                jd = jp_obj.get("detail") or jp_obj.get("unmodifiedDetail") or ""
                cd = cn_obj.get("detail") or cn_obj.get("unmodifiedDetail") or ""
                if not jd or not cd:
                    continue
                self._add_detail(jd, cd)
                self._add_clauses(jd, cd)

    def _add_name(self, jp: str, cn: str) -> None:
        jp, cn = str(jp).strip(), str(cn).strip()
        if not jp or not cn:
            return
        self.name[jp][cn] += 1

    def _add_detail(self, jp: str, cn: str) -> None:
        jp, cn = str(jp).strip(), str(cn).strip()
        if not jp or not cn:
            return
        jp_tokens = TOKEN_RE.findall(jp)
        cn_tokens = TOKEN_RE.findall(cn)
        if len(jp_tokens) != len(cn_tokens):
            return
        key = _norm_key(jp)
        tpl, n = _cn_template(cn)
        if key and n == len(jp_tokens):
            self.detail[key][(tpl, n)] += 1

    def _add_clauses(self, jp: str, cn: str) -> None:
        js, jsep = split_detail(jp)
        cs, csep = split_detail(cn)
        if len(js) != len(cs) or len(js) < 1:
            return
        for a, b in zip(js, cs):
            a, b = str(a).strip(), str(b).strip()
            if not a or not b:
                continue
            at, bt = TOKEN_RE.findall(a), TOKEN_RE.findall(b)
            if len(at) != len(bt):
                continue
            key = _norm_key(a)
            tpl, n = _cn_template(b)
            if key and n == len(at):
                self.clause[key][(tpl, n)] += 1

    def _pick(self, counter: Counter, jp: str):
        if not counter:
            return None
        # Counter 的多数票；同一 key 多译法时取频次最高
        for tpl, n in sorted(counter, key=lambda x: (-counter[x], str(x[0]))):
            if isinstance(tpl, str) and "\x00" in tpl or n:
                out = _apply_template(tpl, jp) if n else tpl
            else:
                out = tpl
            if out:
                return out
        return None

    def translate_name(self, jp: str):
        c = self.name.get(str(jp or "").strip())
        if not c:
            return None
        return c.most_common(1)[0][0]

    def translate_detail(self, jp: str):
        jp = str(jp or "").strip()
        key = _norm_key(jp)
        c = self.detail.get(key)
        if c:
            info = c.most_common(1)[0][0]
            out = _apply_template(info[0], jp) if info[1] else info[0]
            if out:
                return out
        segs, seps = split_detail(jp)
        if len(segs) <= 1:
            return None
        out = []
        for i, seg in enumerate(segs):
            c = self.clause.get(_norm_key(seg))
            if not c:
                return None
            info = c.most_common(1)[0][0]
            cn = _apply_template(info[0], seg) if info[1] else info[0]
            if not cn:
                return None
            out.append(cn)
            if i < len(seps):
                out.append(seps[i])
        return "".join(out)

    def translate(self, key: str, jp: str):
        if lookup_key(key) == "name":
            return self.translate_name(jp)
        return self.translate_detail(jp)

    def glossary(self) -> dict[str, str]:
        g = dict(EXTRA_GLOSSARY)
        d = _json_load(TRAIT_TRANSLATIONS, {})
        if isinstance(d, dict):
            # trait_translations 是 key -> cn；不把英文/系统 key 全丢给模型，补常用项即可
            for k, v in list(d.items())[:160]:
                if isinstance(v, str) and v:
                    g[str(k)] = v
        return g


# ------------------------- overlays / raw translation -------------------------

def load_manual() -> dict:
    p = _json_load(MANUAL_PATH, {})
    return p if isinstance(p, dict) else {}


def load_cache() -> dict:
    p = _json_load(CACHE_PATH, {})
    return p if isinstance(p, dict) else {}


def save_cache(payload: dict) -> None:
    _json_dump(CACHE_PATH, payload)


def _manual_fields(payload: dict) -> dict[str, dict]:
    out = {}
    for sid, item in ((payload.get("servants") or {}) if isinstance(payload, dict) else {}).items():
        if not isinstance(item, dict):
            continue
        fields = item.get("fields") or {}
        if isinstance(fields, dict):
            out[str(sid)] = fields
    return out


def _cache_fields(payload: dict) -> dict[str, dict]:
    out = {}
    for sid, fields in ((payload.get("entries") or {}) if isinstance(payload, dict) else {}).items():
        if isinstance(fields, dict):
            out[str(sid)] = fields
    return out


def resolve_fields(sid: str, manual: dict | None = None,
                   cache: dict | None = None) -> dict[str, dict]:
    """返回该从者当前有效的翻译字段（人工覆盖优先于缓存）；hash 不匹配视为失效。"""
    manual = _manual_fields(manual if manual is not None else load_manual()).get(str(sid), {})
    cache = _cache_fields(cache if cache is not None else load_cache()).get(str(sid), {})
    out = {}
    for src in (cache, manual):       # manual last wins
        for key, ent in (src or {}).items():
            if not isinstance(ent, dict):
                continue
            cn = str(ent.get("cn") or "").strip()
            if not cn:
                continue
            if ent.get("jp_hash"):
                # hash 在调用方按当前 raw 验证；这里只保存，解析时验证
                pass
            out[str(key)] = {
                "cn": cn,
                "jp_hash": str(ent.get("jp_hash") or ""),
                "jp": str(ent.get("jp") or ""),
                "method": str(ent.get("method") or ("human" if src is manual else "cache")),
                "reviewed": bool(ent.get("reviewed") or src is manual),
            }
    return out


def lookup_translation(sid: str, key: str, jp: str,
                       manual: dict | None = None,
                       cache: dict | None = None) -> str | None:
    """按当前 JP 原文取译文；人工覆盖优先，hash 不匹配不应用。"""
    manual_map = _manual_fields(manual) if manual is not None else None
    cache_map = _cache_fields(cache) if cache is not None else None
    fields = resolve_fields(sid, manual=manual, cache=cache)
    # resolve_fields 不校验 hash；这里针对当前字段检查
    for source in (manual_map, cache_map):
        if source is None:
            continue
        ent = source.get(str(sid), {}).get(key)
        if isinstance(ent, dict) and ent.get("cn"):
            h = str(ent.get("jp_hash") or "")
            if h and h != sha(jp):
                continue
            if h and h == sha(jp):
                return str(ent["cn"]).strip()
            # 兼容手工文件只写 jp 原文、不写 hash
            if not h and str(ent.get("jp") or "").strip() == str(jp or "").strip():
                return str(ent["cn"]).strip()
    # 最后由 resolve_fields 再检查一次（一般不会走到）
    ent = fields.get(str(key))
    if ent and (not ent.get("jp_hash") or ent.get("jp_hash") == sha(jp)):
        return ent["cn"]
    return None


def translated_raw(sid: str, jp_data: dict | None = None,
                   manual: dict | None = None,
                   cache: dict | None = None) -> tuple[dict, int]:
    """返回把可翻译字段替换成中文后的 raw 深拷贝及命中字段数（未命中保留日文）。"""
    base = copy.deepcopy(jp_data if jp_data is not None else load_raw(sid, "JP"))
    manual = load_manual() if manual is None else manual
    cache = load_cache() if cache is None else cache
    hits = 0
    for key, jp_text in _field_pairs_for_raw(base):
        cn = lookup_translation(sid, key, jp_text, manual=manual, cache=cache)
        if not cn:
            continue
        cn = str(cn).strip()
        if not cn:
            continue
        _set_field(base, key, cn)
        hits += 1
    return base, hits


def _set_field(data: dict, key: str, cn: str) -> None:
    parts = key.split(":")
    if key == "servant:name":
        data["name"] = cn
        return
    if len(parts) != 3:
        return
    kind, ident, field = parts
    if field not in ("name", "detail"):
        return
    def set_obj(obj):
        if field == "detail":
            obj["detail"] = cn
            # 不覆盖 unmodifiedDetail? generate 使用 detail；保持兼容
        else:
            obj["name"] = cn
    if kind == "skills":
        for obj in data.get("skills") or []:
            if str(obj.get("id") or "") == ident:
                set_obj(obj)
    elif kind == "nps":
        for obj in data.get("noblePhantasms") or []:
            if str(obj.get("id") or "") == ident:
                set_obj(obj)
    elif kind == "classPassive":
        for obj in data.get("classPassive") or []:
            if str(obj.get("id") or "") == ident:
                set_obj(obj)
    elif kind == "appendPassive":
        for ap in data.get("appendPassive") or []:
            obj = ap.get("skill") or {}
            if str(obj.get("id") or "") == ident:
                set_obj(obj)


def field_kind(key: str) -> str:
    return "name" if (key == "servant:name" or key.endswith(":name")) else "detail"


# ------------------------- 展示文本（MD / 卡片模型）替换 -------------------------

NP_TYPE_CN = {
    "対人宝具": "对人宝具", "対軍宝具": "对军宝具", "対城宝具": "对城宝具",
    "対界宝具": "对界宝具", "対人宝具（自身）": "对人宝具（自身）",
    "対軍宝具（自身）": "对军宝具（自身）",
}
DISPLAY_SECTIONS = ("持有技能", "宝具", "职阶技能", "追加技能")
# 这些区段不参与试译（资料/语音由 canonical 只以日文原文展示）
SKIP_DISPLAY_SECTIONS = ("资料", "语音", "视觉资源", "材料需求", "进度", "数值")
MARKUP_PRESERVE = ("**", "|", "[[", "]]", "<", ">", "〔", "〕")


def _bracket_pairs(jp: str, cn: str) -> dict[str, str]:
    out = {}
    for open_c, close_c in (("〔", "〕"), ("<", ">")):
        ja = re.findall(re.escape(open_c) + r"([^" + re.escape(close_c) + r"]+)" +
                        re.escape(close_c), jp or "")
        ca = re.findall(re.escape(open_c) + r"([^" + re.escape(close_c) + r"]+)" +
                        re.escape(close_c), cn or "")
        if len(ja) == len(ca):
            for a, b in zip(ja, ca):
                if a and b:
                    out[open_c + a + close_c] = open_c + b + close_c
    return out


def _detail_key_variants(jp: str):
    jp = str(jp or "").strip()
    if not jp:
        return []
    out = [jp, jp.replace("▲", "").strip()]
    # 生成器会按 ＆/＋/+ 拆段并清 ▲
    for seg in re.split(r"[＆&＋+]", jp):
        s = seg.strip()
        if s:
            out.append(s)
            out.append(s.replace("▲", "").strip())
    return [x for x in dict.fromkeys(out) if x]


def display_handbook(sid: str, jp_raw: dict | None = None,
                     manual: dict | None = None,
                     cache: dict | None = None) -> dict[str, str]:
    """把当前缓存的 raw 字段译文展开为展示文本替换表（JP→CN）。"""
    manual = load_manual() if manual is None else manual
    cache = load_cache() if cache is None else cache
    jp_raw = jp_raw if jp_raw is not None else load_raw(sid, "JP")
    pairs: dict[str, str] = {}
    # 静态类型
    pairs.update(NP_TYPE_CN)
    # 展示行补充（display）只做整行匹配，不加入片段替换表，避免逐行输出互相串改。
    # raw 字段
    for key, jp in _field_pairs_for_raw(jp_raw):
        cn = lookup_translation(sid, key, jp, manual=manual, cache=cache)
        if not cn:
            continue
        cn = str(cn).strip()
        if not cn:
            continue
        if lookup_key(key) == "name":
            pairs[jp.strip()] = cn
            pairs[jp.strip().replace("▲", "")] = cn
        else:
            pairs[jp.strip()] = cn
            # 拆段对应
            ja = re.split(r"([＆&＋+])", jp)
            ca = re.split(r"([＆&＋+])", cn)
            if len(ja) == len(ca):
                for jseg, cseg in zip(ja[0::2], ca[0::2]):
                    a, b = jseg.strip(), cseg.strip()
                    if a and b:
                        pairs[a] = b
                        pairs[a.replace("▲", "").strip()] = b.replace("▲", "").strip()
            # 括号/尖括号术语
            pairs.update(_bracket_pairs(jp, cn))
    # 长词优先，避免短词先替换破坏长句
    return dict(sorted(pairs.items(), key=lambda kv: (-len(kv[0]), kv[0])))


def apply_display_pairs(text: str, pairs: dict[str, str]) -> str:
    out = str(text or "")
    for jp, cn in pairs.items():
        if jp and jp in out:
            out = out.replace(jp, cn)
    return out


def residual_japanese(line: str) -> bool:
    """是否还残留日文假名（不含 ・ 与长音符号，避免误伤中文标点）。"""
    return bool(KANA_RE.search(line or ""))


def _md_sections(text: str):
    """返回 [(section, [lines])]；首行前的标题单独作为 ('', [...])。"""
    cur = ""
    buf = []
    out = []
    for line in (text or "").splitlines(True):
        m = re.match(r"^##\s+(.+?)\s*$", line)
        if m:
            if buf or cur:
                out.append((cur, buf))
            cur = m.group(1).strip()
            buf = [line]
        else:
            buf.append(line)
    if buf or cur:
        out.append((cur, buf))
    return out


def translate_jp_md(md: str, sid: str, jp_raw: dict | None = None,
                    manual: dict | None = None,
                    cache: dict | None = None,
                    return_residual: bool = False):
    """把 JP generated MD 的展示文本换成试译，保留数值/表格/资源行。

    返回翻译后的 MD；return_residual=True 时返回 (md, [残留日文行])。
    """
    manual = load_manual() if manual is None else manual
    cache = load_cache() if cache is None else cache
    jp_raw = jp_raw if jp_raw is not None else load_raw(sid, "JP")
    pairs = display_handbook(sid, jp_raw, manual, cache)
    display = {}
    for src in (cache.get("display") or {}, manual.get("display") or {}):
        if isinstance(src, dict):
            for k, v in src.items():
                if isinstance(v, str):
                    display[str(k)] = {"cn": v}
                elif isinstance(v, dict) and v.get("cn"):
                    display[str(k)] = v
    # 先在原行上做精确展示补译（支持人工 display）
    lines_out = []
    residual = []
    section = ""
    for line in (md or "").splitlines():
        m = re.match(r"^##\s+(.+?)\s*$", line)
        if m:
            section = m.group(1).strip()
            lines_out.append(line)
            continue
        if section in SKIP_DISPLAY_SECTIONS:
            lines_out.append(line)
            continue
        if not line.strip():
            lines_out.append(line)
            continue
        trans = None
        if line in display:
            v = display[line]
            trans = v.get("cn") if isinstance(v, dict) else str(v)
        if not trans:
            trans = apply_display_pairs(line, pairs)
            if trans in display:
                v = display[trans]
                trans = v.get("cn") if isinstance(v, dict) else str(v)
        if residual_japanese(trans) and not line.startswith(("|", "###", "#")):
            # 表格行/标题行通常是结构标签，残余日文提示需要额外处理
            residual.append(trans)
        elif residual_japanese(trans) and (line.startswith("|") or line.startswith("###") or line.startswith("#")):
            residual.append(trans)
        lines_out.append(trans)
    out = "\n".join(lines_out)
    if md.endswith("\n") and not out.endswith("\n"):
        out += "\n"
    if return_residual:
        return out, list(dict.fromkeys(residual))
    return out


def validate_display_line(jp: str, cn: str) -> list[str]:
    """展示行（Markdown 片段）的结构校验：保留标记/数字/括号。"""
    errs = validate_translation(jp, cn)
    for tok in ("**", "|", "[[", "]]", "###"):
        if (jp or "").count(tok) != (cn or "").count(tok):
            errs.append(f"markup {tok} mismatch")
    return errs


def has_translation(sid: str, jp_raw: dict | None = None,
                    manual: dict | None = None, cache: dict | None = None) -> bool:
    manual = load_manual() if manual is None else manual
    cache = load_cache() if cache is None else cache
    jp_raw = jp_raw if jp_raw is not None else load_raw(sid, "JP")
    for key, jp in _field_pairs_for_raw(jp_raw):
        if lookup_translation(sid, key, jp, manual=manual, cache=cache):
            return True
    return False
