#!/usr/bin/env python3
"""FGO 知识库全量同步编排器 v1

按顺序执行各数据类型的增量同步脚本，统一处理：
  1. 预下载依赖文件（generate_ce.py / fetch_events.py 需要 /tmp 预置文件）
  2. 按类型依次运行增量脚本（失败不中断，继续后续）
  3. 汇总运行报告

用法:
  python3 scripts/sync_all.py                 # 默认: 跳过卡池（Mooncell 爬虫）
  python3 scripts/sync_all.py --with-gacha    # 包含卡池同步（banner 需人工确认）
  python3 scripts/sync_all.py --only servants # 只跑指定类型（逗号分隔）
"""
import json, os, subprocess, sys, time
from datetime import datetime, timezone

WIKI = os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki"))
SCRIPTS = os.path.join(WIKI, "scripts")

# 各类型: (脚本名, 需要预下载的 /tmp 依赖文件, 说明)
STEPS = [
    ("servants", "fetch_servants.py", [], "CN从者拉取(ETag 增量)"),
    ("servants_jp", "fetch_jp_servants.py", [], "JP从者拉取(ETag 增量)"),
    ("jp_translations", "gen_jp_translations.py", [], "JP-only 从者中文试译缓存（人工/记忆库/AI）"),
    ("atlas_exports", "fetch_atlas_exports.py", [], "Atlas 导出（war/shop/gacha/basic_equip/event）"),
    ("servant_dates", "servant_dates.py", [], "从者实装日期与 wiki 资料更新时间"),
    ("servants_gen", "gen_canonical_servants.py", [], "从者 canonical MD 生成（双语/进度）"),
    ("servants_map", "rebuild_servants_id.py", [], "从者ID映射重建"),
    ("references", "gen_references.py", [], "从者资料/语音引用（ID，双语）"),
    ("craft_essences", "generate_ce.py",
     ["/tmp/cn_nice_equip.json", "/tmp/jp_nice_equip.json"], "礼装(CN+JP)"),
    ("craft_essences_jp", "fill_ce_jp_names.py", [], "礼装日文名（Atlas JP）"),
    ("ce_canonical", "gen_canonical_ce.py", [], "礼装 canonical MD（raw 直出、双语）"),
    ("data_artifacts", "gen_machine_data.py", [], "机器契约数据（下游用）"),
    ("bond_svt", "gen_bond_bonus_data.py", [], "羁绊加成达标名单（Mooncell 校订）"),
    ("cards_all", "gen_servant_cards.py", [], "从者卡机器契约（CN/JP 单文件）"),
    ("servant_materials", "gen_servant_materials.py", [], "从者素材需求契约（灵基/技能/追加）"),
    ("traits", "gen_trait_stats.py", [], "特性反向索引 + data/traits.json"),
    ("tokou", "gen_tokou_overview.py", [], "特攻一览/万物特攻 + data/tokou.json"),
    ("strengthenings", "gen_strengthenings.py", [], "待强化清单"),
    ("events", "fetch_events.py",
     ["/tmp/cn_basic_event.json", "/tmp/jp_basic_event.json"], "活动 raw（CN+JP）"),
    ("events_canonical", "gen_canonical_events.py", [], "活动 canonical MD（raw 直出）"),
    ("official", "fetch_official_announcements.py", [], "官网公告（活动/维护/卡池，最近一年）"),
    ("items", "sync_items.py", [], "道具"),
    ("material_drops", "gen_material_drops.py", [], "素材掉落契约（JP 自由本 + CN/JP 道具名）"),
    ("mystic_codes", "sync_mystic_codes.py", [], "御主礼装"),
    ("command_codes", "sync_command_codes.py", [], "指令纹章"),
    ("campaigns", "sync_campaigns.py", [], "特殊奖励时段(Campaign)"),
]
GACHA_STEP = ("gacha", "fetch_mooncell_gacha.py", [], "卡池(Mooncell, banner人工确认)")
# 末尾步骤：生成 FGOUID DB 契约（必须在 cards_all / events_canonical / 可选 gacha 之后）
DB_CONTRACTS_STEP = ("db_contracts", "gen_db_contracts.py", [],
                     "FGOUID DB 契约（活动/卡池/台词/羁绊礼装）")

# 需要额外命令行参数的步骤
STEP_ARGS = {
    # gen_canonical_servants.py 已移除 --changed；增量由内部 raw diff 处理
}

# 试译缓存步骤：默认只用人工/记忆库/已有缓存；设置 JP_TRANSLATION_AI=1 才允许同步时调用 AI。
# 该步骤失败（含 AI 网络错误）不阻断主同步，保留缓存并回退日文。
SOFT_STEPS = {"jp_translations", "material_drops", "official"}

# 预下载: 需要 /tmp 依赖的脚本所需基础文件
PREREQ = {
    "/tmp/cn_nice_equip.json": "https://api.atlasacademy.io/export/CN/nice_equip_lore.json",
    "/tmp/jp_nice_equip.json": "https://api.atlasacademy.io/export/JP/nice_equip_lore.json",
    "/tmp/cn_basic_event.json": "https://api.atlasacademy.io/export/CN/basic_event.json",
    "/tmp/jp_basic_event.json": "https://api.atlasacademy.io/export/JP/basic_event.json",
}


def _attempts() -> int:
    try:
        return max(1, min(5, int(os.environ.get("FGO_SYNC_ATTEMPTS", "3"))))
    except (TypeError, ValueError):
        return 3


def download(url, dest, timeout=300):
    import urllib.request
    if os.path.exists(dest):
        age = (time.time() - os.path.getmtime(dest)) / 86400
        if age < 1:  # 24小时内已有则跳过
            print(f"  ✓ {dest} 已存在({age:.1f}天前)")
            return True
    print(f"  ↓ 下载 {url} → {dest}")
    req = urllib.request.Request(url, headers={"User-Agent": "fgo-wiki/1.0"})
    attempts = _attempts()
    last = None
    for i in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = resp.read()
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "wb") as f:
                f.write(data)
            print(f"  ✓ {dest} ({len(data)/1024/1024:.1f}MB)")
            return True
        except Exception as e:
            last = e
            if i < attempts:
                wait = min(20, 3 * i)
                print(f"  ↻ 下载失败（{type(e).__name__}: {e}），{wait}s 后重试 {i}/{attempts}")
                time.sleep(wait)
    print(f"  ✗ 下载失败 {url}: {last}")
    return False


def run_step(name, script, deps, desc, enabled=True):
    if not enabled:
        print(f"\n⏭ [{name}] {desc} — 跳过")
        return None
    print(f"\n▶ [{name}] {desc}")
    # 预下载依赖
    ok = True
    for dep in deps:
        if dep in PREREQ:
            if not download(PREREQ[dep], dep):
                ok = False
    if not ok:
        print(f"  ✗ 依赖下载失败，跳过 {name}")
        return False
    # 运行脚本
    script_path = os.path.join(SCRIPTS, script)
    if not os.path.exists(script_path):
        print(f"  ✗ 脚本不存在: {script_path}")
        return False
    extra_args = STEP_ARGS.get(name, [])
    if name == "jp_translations":
        ai_on = os.environ.get("JP_TRANSLATION_AI", "").strip().lower() in ("1", "true", "yes", "on")
        extra_args = ["--apply"] + ([] if ai_on else ["--no-ai"])
    attempts = _attempts()
    for attempt in range(1, attempts + 1):
        try:
            r = subprocess.run(
                [sys.executable, script_path] + extra_args,
                cwd=WIKI, capture_output=True, text=True, timeout=1800)
            out = (r.stdout or "") + (r.stderr or "")
            # 只显示尾部关键信息
            lines = [l for l in out.splitlines() if l.strip()]
            tail = "\n".join(lines[-8:])
            print(f"  退出码: {r.returncode}")
            print(f"  --- 尾部输出 ---\n{tail}")
            if r.returncode == 0:
                return True
            if attempt < attempts:
                wait = min(20, 3 * attempt)
                print(f"  ↻ 失败，{wait}s 后重试 {attempt + 1}/{attempts}")
                time.sleep(wait)
                continue
            return False
        except subprocess.TimeoutExpired:
            print(f"  ✗ 超时(30min)")
            if attempt < attempts:
                wait = min(20, 3 * attempt)
                print(f"  ↻ 超时，{wait}s 后重试 {attempt + 1}/{attempts}")
                time.sleep(wait)
                continue
            return False
        except Exception as e:
            print(f"  ✗ 运行异常: {e}")
            if attempt < attempts:
                wait = min(20, 3 * attempt)
                print(f"  ↻ 运行异常，{wait}s 后重试 {attempt + 1}/{attempts}")
                time.sleep(wait)
                continue
            return False
    return False


def main():
    args = sys.argv[1:]
    with_gacha = "--with-gacha" in args
    only = None
    if "--only" in args:
        i = args.index("--only")
        only = set(args[i + 1].split(","))

    print(f"=== FGO 知识库全量同步 === {datetime.now(tz=timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    print(f"模式: {'含卡池' if with_gacha else '不含卡池(Mooncell)'}" +
          (f" | 仅: {','.join(sorted(only))}" if only else ""))

    results = []
    steps = STEPS + ([GACHA_STEP] if with_gacha else []) + [DB_CONTRACTS_STEP]
    for name, script, deps, desc in steps:
        if only and name not in only:
            continue
        ok = run_step(name, script, deps, desc)
        results.append((name, desc, ok))

    # 汇总
    print("\n" + "=" * 50)
    print("同步结果汇总:")
    for name, desc, ok in results:
        status = "✅" if ok else ("⏭" if ok is None else ("⚠" if name in SOFT_STEPS else "❌"))
        print(f"  {status} [{name}] {desc}")

    failed = [r for r in results if r[2] is False and r[0] not in SOFT_STEPS]
    if failed:
        print(f"\n⚠ {len(failed)} 项失败: {', '.join(r[0] for r in failed)}")
        print("请检查上方对应脚本输出，修复后重跑（脚本幂等，可重复执行）")
        sys.exit(1)
    print("\n✅ 全部完成")


if __name__ == "__main__":
    main()
