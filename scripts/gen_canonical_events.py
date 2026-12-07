#!/usr/bin/env python3
"""活动 canonical：同一 ID 的 CN/JP 合并为 entities/events/{id}.md。"""
import os, re
from pathlib import Path
WIKI=Path(os.path.expanduser(os.environ.get("FGO_WIKI","~/fgo-wiki")))
SRC=WIKI/"entities"/"events"

def split(t):
    head,i=[],0; lines=t.splitlines()
    while i<len(lines) and not lines[i].startswith("## "): head.append(lines[i]); i+=1
    secs,cur,buf={},None,[]
    for line in lines[i:]:
        m=re.match(r"^##\s+(.+?)\s*$",line)
        if m:
            if cur: secs[cur]="\n".join(buf).rstrip()
            cur,buf=m.group(1).strip(),[]
        elif cur: buf.append(line)
    if cur: secs[cur]="\n".join(buf).rstrip()
    return head,secs

def kv(b):
    d={}
    for line in b.splitlines():
        m=re.match(r"^\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*$",line)
        if m and m.group(1).strip() not in ("属性","字段"): d[m.group(1).strip()]=m.group(2).strip()
    return d

def build(eid):
    c=SRC/"CN"/f"{eid}.md"; j=SRC/"JP"/f"{eid}.md"
    cn=c.read_text(encoding="utf-8") if c.is_file() else None
    jp=j.read_text(encoding="utf-8") if j.is_file() else None
    if not cn and not jp: return None
    hc,sc=split(cn) if cn else ([],{}); hj,sj=split(jp) if jp else ([],{})
    cn_name=(hc[0].lstrip("# ").strip() if hc else ""); jp_name=(hj[0].lstrip("# ").strip() if hj else "")
    base=kv(sc.get("基础信息","")) or kv(sj.get("基础信息",""))
    out=[f"# {cn_name or jp_name}"+(f"｜{jp_name}" if jp_name and jp_name!=cn_name else ""),"",
         f"> **ID**: {base.get('ID',eid)} | **类型**: {base.get('类型','')}",
         f"> **国服实装**: {'✅ 已实装' if cn else '❌ 未实装'}"]
    out += ["","## 基础","",f"- 中文名：{cn_name or '—（未实装）'}",f"- 日文原名：{jp_name or '—'}",
            f"- 类型：{base.get('类型','')}"]
    if base.get("短名"): out.append(f"- 短名：{base.get('短名')}")
    # 时间：保两服档期（进度参考）
    tc,tj=kv(sc.get("时间","")),kv(sj.get("时间",""))
    out += ["","## 档期","","| 项目 | 国服 | 日服 |","|---|---|---|"]
    for k in ("公告时间","开始时间","结束时间"):
        out.append(f"| {k} | {tc.get(k,'—')} | {tj.get(k,'—')} |")
    # 其余章节按语文分段
    for title in ("内容","奖励","加成","卡池","关联内容"):
        bc,bj=sc.get(title),sj.get(title)
        if bc or bj:
            out += ["",f"## {title}",""]
            if bc: out += ["### 中文","",bc.strip(),""]
            if bj: out += ["### 日文","",bj.strip(),""]
    out += ["","## 进度","","| 项目 | 国服状态 | 备注 |","|---|---|---|",
            f"| 活动实装 | {'✅ 已实装' if cn else '❌ 未实装'} | |",
            f"| 日文数据 | {'✅ 已收录' if jp else '— 未收录'} | |"]
    return "\n".join(out).rstrip()+"\n"

def main():
    ids=set()
    for r in ("CN","JP"):
        ids|={p.stem for p in (SRC/r).glob("*.md") if p.stem!="index"}
    n=0
    for eid in sorted(ids,key=lambda x:int(x) if x.isdigit() else 0):
        md=build(eid)
        if md: (SRC/f"{eid}.md").write_text(md,encoding="utf-8"); n+=1
    print(f"✓ canonical events: {n} 份")
if __name__=="__main__": raise SystemExit(main())
