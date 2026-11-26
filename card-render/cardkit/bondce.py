"""羁绊加成礼装反查：读 fgo-wiki 的索引表，得到某从者可吃到的礼装与条件短词。

数据源（唯一）：
  ~/fgo-wiki/entities/bond-ce/从者适配反查.md   —— 从者 → 礼装列表
  ~/fgo-wiki/entities/bond-ce/index.md          —— 礼装编号 → 名称
"""
from __future__ import annotations
import re
from pathlib import Path

WIKI = Path.home() / "fgo-wiki"
REVERSE = WIKI / "entities/bond-ce/从者适配反查.md"
INDEX = WIKI / "entities/bond-ce/index.md"

# 条件原文 → (卡片金色词, 需要的特性)。金色词优先用 wiki 特性原词。
# 条件里的叫法 → 从者特性/阵营里的实际词
TERM_ALIAS = {
    "拥有灵衣之人": "持有灵衣之人",
    "星属性": "星", "天属性": "天", "地属性": "地", "人属性": "人", "兽属性": "兽",
    "七骑士职阶": "七骑士职阶",     # 由职阶推导出来的伪特性
    "兽科从者": "兽科从者", "活在当下的人类": "活在当下的人类",
}
SEVEN_KNIGHTS = {"saber", "archer", "lancer", "rider", "caster", "assassin", "berserker"}
_STAGE = re.compile(r"〔仅[^〕]*〕")     # 〔仅第4阶段〕这类修饰不参与判断
_TERM = re.compile(r"〔([^〕]+)〕")


def _cond_terms(cond: str) -> list[str]:
    return _TERM.findall(_STAGE.sub("", cond or ""))


def _short_label(cond: str) -> str:
    """条件短标：拆成单个词用「・」连，别再出现「秩序女」这种拼接词。"""
    return "・".join(_cond_terms(cond)) or cond


def _ce_names() -> dict[str, str]:
    names: dict[str, str] = {}
    for line in INDEX.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\|\s*(No\.\d+)\s*\|\s*\[([^\]]+)\]", line)
        if m:
            names[m.group(1)] = m.group(2)
    return names


def lookup(collection_no: int) -> list[dict]:
    """按图鉴编号取该从者可吃到的限定羁绊礼装。

    返回 [{no, name, cond, short, bonus}]，cond 为原始条件文字。
    """
    names = _ce_names()
    for line in REVERSE.read_text(encoding="utf-8").splitlines():
        if f"(#{collection_no})" not in line:
            continue
        cell = line.rsplit("|", 2)[1]
        out = []
        for seg in cell.split("；"):
            seg = seg.strip()
            if not seg:
                continue
            m = re.search(r"(No\.\d+)", seg)                  # 礼装编号
            b = re.search(r"(\+\d+%)", seg)                   # 加成
            cond = re.sub(r"\s*\+\d+%（No\.\d+）", "", seg).strip("（） ")
            cond = cond.strip("（）")
            if not m:
                continue
            out.append({
                "no": m.group(1),
                "name": names.get(m.group(1), ""),
                "cond": cond,
                "short": _short_label(cond),
                "bonus": b.group(1) if b else "",
            })
        return out
    return []


def fit(collection_no: int, traits: list[str], klass: str = "") -> tuple[list[str], set[str]]:
    """按该从者实际特性，算出能吃到加成的金色词 + 已被金色词消费的特性。

    条件按〔词〕逐个匹配：命中的词各自高亮；未在特性行出现的词（如「女性」）只算条件、不上色。
    """
    have = set(traits)
    if (klass or "").lower() in SEVEN_KNIGHTS:
        have.add("七骑士职阶")
    gold, consumed = [], set()
    for ce in lookup(collection_no):
        cond = ce.get("cond", "")
        terms = _cond_terms(cond)
        if not terms:
            continue
        norm = [TERM_ALIAS.get(t, t) for t in terms]
        hit = [t for t in norm if t in have]
        if "或" in cond:
            ok, words = bool(hit), hit
        else:
            ok = len(hit) == len(norm)
            words = norm if ok else []
        if not ok:
            continue
        for w in words:
            if w in traits and w not in gold:
                gold.append(w)
        consumed.update(w for w in words if w in have)
    return gold, consumed


def gold_terms(collection_no: int) -> list[str]:
    """金色礼装适性词（按礼装顺序去重）。"""
    seen, out = set(), []
    for ce in lookup(collection_no):
        t = ce["short"]
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out


if __name__ == "__main__":
    import json, sys
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    print(json.dumps(lookup(n), ensure_ascii=False, indent=2))
    print("gold:", gold_terms(n))
