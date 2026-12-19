#!/usr/bin/env python3
"""生成 references/lore|voices/{内部ID}.md（一个文件内 中/日 两段）。

数据源：raw/servants/{CN,JP}/{id}.json 的 profile。
文件名用内部 ID，避免同名从者（本体/泳装/Alter）和 CN/JP 同名互相覆盖。
generate.py 不再写 references，只负责在从者 MD 里生成 [[资料/{id}]] 链接。
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

WIKI = Path(os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki")))
RAW = WIKI / "raw" / "servants"

try:
    import fgo_api_types  # noqa: F401
except ImportError:
    for cand in (os.environ.get("FGO_DEPS"), os.path.expanduser("~/fgo/.deps"),
                 os.path.expanduser("~/fgo/.deps")):
        if cand and Path(cand).is_dir() and cand not in sys.path:
            sys.path.insert(0, cand)
OUT_LORE = WIKI / "references" / "lore"
OUT_VOICE = WIKI / "references" / "voices"


def _voice_type_names() -> dict:
    spec = importlib.util.spec_from_file_location("fgo_generate_refs", WIKI / "generate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return getattr(mod, "VOICE_TYPE_NAMES", {})


def _raw(region: str, sid: str):
    p = RAW / region / f"{sid}.json"
    if not p.is_file():
        return None
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    if int(d.get("collectionNo") or 0) <= 0:
        return None
    return d


def _lore_block(data: dict) -> list[str]:
    profile = data.get("profile") or {}
    illustrator = profile.get("illustrator", "")
    cv = profile.get("cv", "")
    comments = profile.get("comments") or []
    if not (illustrator or cv or comments):
        return []
    out = [f"- **画师**: {illustrator}", f"- **声优**: {cv}", ""]
    for c in comments:
        out.append(f"### 资料 {c.get('id', '?')}")
        out.append(c.get("comment", ""))
        out.append("")
    return out


def _voice_block(data: dict, type_names: dict) -> list[str]:
    voices = (data.get("profile") or {}).get("voices") or []
    if not voices:
        return []
    by_type = defaultdict(list)
    for vg in voices:
        by_type[vg.get("type", "")].append(vg)
    out: list[str] = []
    for vtype, groups in by_type.items():
        label = type_names.get(vtype, vtype)
        out += [f"### {label}", ""]
        for vg in groups:
            vp = int(vg.get("voicePrefix") or 0)
            if len(groups) > 1 or vp > 0:
                out += [f"#### {'形态' + str(vp) if vp > 0 else '基础'}", ""]
            for vl in vg.get("voiceLines", []) or []:
                vname = vl.get("name", "")
                vtext = vl.get("text", "")
                if isinstance(vtext, list):
                    vtext = " ".join(vtext)
                vtext = str(vtext).replace("[r]", "").replace("\\n", " ").strip()
                if vtext:
                    out.append(f"- **{vname}**: {vtext[:200]}")
            out.append("")
    return out


def _write(path: Path, title: str, sections: list[tuple[str, list[str]]]) -> bool:
    bodies = [(label, lines) for label, lines in sections if lines]
    lines = [f"# {title}", ""]
    if not bodies:
        lines += ["（暂无数据）", ""]
    for label, body in bodies:
        lines += [f"## {label}", ""] + body
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return True


def main() -> int:
    type_names = _voice_type_names()
    ids = set()
    for region in ("CN", "JP"):
        for p in (RAW / region).glob("*.json"):
            ids.add(p.stem)
    n_lore = n_voice = 0
    for sid in sorted(ids, key=lambda x: int(x) if x.isdigit() else 0):
        cn = _raw("CN", sid)
        jp = _raw("JP", sid)
        if not cn and not jp:
            continue
        lore_sections = []
        voice_sections = []
        if cn:
            lore_sections.append(("中文", _lore_block(cn)))
            voice_sections.append(("中文", _voice_block(cn, type_names)))
        if jp:
            lore_sections.append(("日文", _lore_block(jp)))
            voice_sections.append(("日文", _voice_block(jp, type_names)))
        if _write(OUT_LORE / f"{sid}.md", f"{sid} - 资料", lore_sections):
            n_lore += 1
        if _write(OUT_VOICE / f"{sid}.md", f"{sid} - 语音", voice_sections):
            n_voice += 1
    print(f"✓ references: lore {n_lore} / voices {n_voice}（ID 命名，中/日分段）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
