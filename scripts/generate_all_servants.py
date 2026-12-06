#!/usr/bin/env python3
"""Generate servant MD files from raw JSON data.

默认增量：只生成缺失的 MD（新拉取的从者）。
--changed: 还重生成「raw 比 MD 新」的从者（raw 刷新后同步 MD）。
--full:    强制全量重新生成（generate.py 模板/规则升级后使用）。
--region:  CN（默认）/ JP。
"""
import json, os, sys, glob, importlib.util

WIKI = os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki"))
REGION = "JP" if "--region" in sys.argv and sys.argv[sys.argv.index("--region") + 1].upper() == "JP" else "CN"
RAW_DIR = os.path.join(WIKI, "raw/servants", REGION)
ENTITY_DIR = os.path.join(WIKI, "entities/servants", REGION)
os.makedirs(ENTITY_DIR, exist_ok=True)

FULL = "--full" in sys.argv
CHANGED = "--changed" in sys.argv

# 手工维护名单（internalId）：不参与通用渲染，MD 全靠人工维护。
# 玛修(No.1/800100)：技能组与宝具按战斗形象(灵衣)整套切换，Atlas 数据无法可靠推导。
MANUAL_SERVANTS = {800100} if REGION == "CN" else set()

sys.path.insert(0, WIKI)
spec = importlib.util.spec_from_file_location("generate", os.path.join(WIKI, "generate.py"))
gen_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen_mod)
generate = gen_mod.generate

raw_files = sorted(glob.glob(os.path.join(RAW_DIR, "*.json")))
print(f"找到 {len(raw_files)} 个原始JSON文件")

# 已有 MD 文件（ID 命名）
existing = set()
for fp in glob.glob(os.path.join(ENTITY_DIR, "*.md")):
    existing.add(os.path.basename(fp).replace(".md", ""))
print(f"已有 {len(existing)} 个MD文件" + ("，全量重生成" if FULL else
      ("，缺失 + raw 更新的都重生成" if CHANGED else "，仅生成缺失项")))

count = 0
skipped = 0
errors = []

for fp in raw_files:
    sid = os.path.basename(fp).replace(".json", "")
    with open(fp, encoding="utf-8") as f:
        data = json.load(f)
    entity_id = str(data.get("id", sid))
    out_path = os.path.join(ENTITY_DIR, f"{entity_id}.md")
    if entity_id.isdigit() and int(entity_id) in MANUAL_SERVANTS:
        skipped += 1
        continue
    if int(data.get("collectionNo") or 0) <= 0:
        # cno=0 = 未实装/隐藏条目（Atlas 数据挖掘占位），不进 MD/卡/检索
        skipped += 1
        continue
    if not FULL and os.path.exists(out_path):
        if not CHANGED or os.path.getmtime(out_path) >= os.path.getmtime(fp):
            skipped += 1
            continue
    try:
        md = generate(data)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(md)
        count += 1
        if count % 50 == 0:
            cno = data.get("collectionNo", "?")
            name = data.get("name", "?")
            print(f"  [{count}/{len(raw_files)}] #{cno} {name}")
    except Exception as e:
        cno = data.get("collectionNo", sid)
        name = data.get("name", "?")
        errors.append(f"#{cno} {name}: {e}")

print(f"\n✅ 生成完成: 新增/更新 {count} 个MD文件" + (f"，跳过已有 {skipped} 个" if skipped else ""))
if errors:
    print(f"⚠  {len(errors)} 个错误:")
    for e in errors[:10]:
        print(f"  - {e}")
