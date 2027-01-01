# FGO 知识库

一个 Fate/Grand Order 的中文数据知识库，数据来自 Atlas Academy API，部分补充参考 Mooncell。全部内容以 Markdown 形式组织，供本地检索、群聊问答和生成图片使用。

## 这是什么

把游戏里散落的数据整理成结构化的 Markdown 文件，方便查询和二次加工。最初是给 QQ 群机器人做问答知识库用的，后来慢慢补齐了从者、礼装、活动、卡池这些数据，现在基本能覆盖日常会问到的东西。

数据是定期同步的：国服新实装、日服先行、活动上线都会补进来，由同步脚本按状态记录只拉新增的部分。

**新从者上线（跨仓库完整流程）**：API 监控 → 拉 JP raw → 中文试译/人工覆盖 → 通用数值解析回归 → FGOUID 落库/验证/发布，
见 FGOUID 文档 `~/fgo/FGOUID/docs/NEW-SERVANT-FLOW.md`。

> 维护者/AI 必须先读 `AGENTS.md`（强制约束）与 FGOUID `docs/DEV-WORKFLOW.md`；
> 数据与契约改动按“文档/契约 → 代码+测试 → 独立 data 提交”的顺序进行。

### 敏感信息门禁

本仓库和 FGOUID 都会自动检查误提交的主机/账号/密钥/本机路径：

```bash
cd <本仓库>
git config core.hooksPath .githooks                      # 每台机器安装一次 pre-commit
.venv/bin/python scripts/check_sensitive.py              # 当前树
.venv/bin/python scripts/check_sensitive.py --staged     # 暂存区
.venv/bin/python scripts/check_sensitive.py --history    # 历史复核（发布前/CI）
```

- 规则只报告 `文件:行 [规则]`，不回显值；合成测试值在 `ALLOW_SYNTHETIC_IDS` 维护。
- 凭据/主机/本机路径不要写进仓库；维护者配置放仓库外（如 `~/.config/fgouid/`），文档用占位符。
- `.github/workflows/sensitive-guard.yml` 在 push/PR 执行同一检查；建议同时在 GitHub 开启 Secret scanning / Push protection。
- 该脚本是兜底，不替代 GitHub 原生保护与人工 review。

## 目录结构

```
fgo-wiki/
├── entities/              # 知识库主体（Markdown，单文件 + 双语 + 进度）
│   ├── servants/          # 从者（按内部 ID 命名，无 CN/JP 目录）
│   ├── craft-essences/    # 概念礼装（按 ID 命名）
│   ├── events/            # 活动（按 ID 命名）
│   ├── gacha/             # 卡池（按 ID 命名 + expired_gacha.md 汇总）
│   ├── command-codes/     # 指令纹章
│   ├── mystic-codes/      # 御主礼装
│   ├── items/             # 道具
│   ├── wars/              # 关卡
│   ├── mechanics/         # 机制文档（伤害公式、NP 获取、buff 系统等）
│   ├── traits/            # 特性反向索引（特性：*.md + index.md，按职阶）
│   ├── bond-ce/           # 羁绊加成礼装 → 从者归属（8 张限定礼装 + 从者反查）
│   └── tokou/             # 特攻一览 + 万物特攻（技能/宝具解析）
├── references/            # 资料/语音（按内部 ID）与技能引用（按技能名），均一文件内中/日两段
├── help/                  # Mila 只读帮助（非每日同步；由 FGOUID docs/mila-help 导出）
│   └── fgouid/            # FGOUID/GsCore 使用手册（Markdown）
├── raw/                   # 原始 API JSON（不入库，可重新拉取）
├── scripts/               # 同步、生成、契约脚本（渲染/出图由 FGOUID 维护）
├── rules/                 # 各实体类型的生成规则（含 JP-only 试译规则 jp_translation.md）
├── overrides/             # 人工修正/核验名单（如 tokou_universal.json）
├── data/                  # 映射表、翻译表、同步状态
├── generate.py            # 从者 MD 主生成脚本（raw → MD 文本；CLI 转 gen_canonical_servants）
├── RULES.md               # 生成规则总索引
└── SCHEMA.md              # 数据结构说明
```

`help/fgouid/` 是给 Mila 只读检索的 FGOUID 使用手册，由 FGOUID 仓库的
`docs/mila-help/` 导出。它属于文档目录，不参与 `scripts/daily_sync.py` 的每日数据提交，
也不应手工改写导出文件。

## 数据规模

| 类型 | 数量 |
|------|------|
| 从者（全量，国服已实装 459） | 489 |
| 概念礼装（canonical MD） | 2725 |
| 活动（canonical MD） | 396 |
| 卡池（canonical MD） | 89 |
| 指令纹章 | 199 |
| 御主礼装 | 26 |

> 特性/特攻数量随 raw 生成，分别以 `entities/traits/index.md` 和 `data/tokou.json` 为准。

## 数据来源

- 主数据：Atlas Academy API（https://api.atlasacademy.io），拉取 `lore=true` 完整版
- 补充数据：Mooncell（https://fgo.wiki），主要用于活动开放条件、卡池信息、灵衣名单等 API 缺失或滞后的部分
- 官网公告：B 站 FGO 官网公告 API（活动/维护/卡池展示数据，`scripts/fetch_official_announcements.py` 清洗为 `data/official_announcements.json`）
- 特性/特攻：`raw/servants` 的 `traits` 与技能/宝具 `functions` 结构化解析；Mooncell 仅作脚本内显式补充

## 机器数据契约（`data/*.json`）

`data/` 下的 JSON 是**给程序读的稳定契约**（FGOUID 等下游只读这些，不直连 Atlas/Mooncell）：

| 文件 | 内容 | 生成 |
|---|---|---|
| `ascension.json` | 战斗形象（第1/2/3阶段+灵衣）的阵营/属性/特性；含属性覆盖、traitAdd、Mooncell 灵衣名（`forms`；`items` 为旧灵基字段兼容）| `scripts/gen_machine_data.py` |
| `servant_cno.json` | 内部 id → 图鉴编号 | 同上 |
| `gacha_ids.json` | 卡池 id → 名称/货币类型/时间/`featured`（UP 从者）/可选 `available`（特殊池官方召唤对象从者，见 `rules/gacha.md`）| `scripts/gen_machine_data.py` |
| `gacha_probability.json` | 全局抽卡概率与保底规则（基础/UP 概率、10 连=11 抽、330 抽保底、福袋/友情点；不按卡池 ID 存；`schema_version=1`，见 `rules/gacha_probability.md`）| 人工维护（带来源与核对日期）|
| `quests.json` | 关卡名 | 同上（`gen_machine_data.py`） |
| `shops.json` | 商店名 | 同上（`gen_machine_data.py`） |
| `ce_names.json` | 礼装 id → 名称（含 1~2★）| 同上 |
| `ce_regions.json` | 礼装 id → 国服/日服名称（羁绊礼装校验）| 同上 |
| `servant_cards.json` | 从者卡模型（`regions.CN/JP` 两投影；JP-only 另有可选 `regions.CN_TL` 中文试译投影）| `scripts/gen_servant_cards.py` |
| `servant_materials.json` | 从者素材需求：灵基再临/技能强化/追加技能强化的阶段 QP 与道具（逐字段 CN 优先、JP 回退；`schema_version=1`，见 `rules/servant_materials.md`）| `scripts/gen_servant_materials.py` |
| `jp_translation_cache.json` | JP-only 中文试译缓存的 raw 字段译文与展示补译（按 `jp_hash` 复用；已入库）| `scripts/gen_jp_translations.py` |
| `strengthenings.json` | 待强化清单与日期 | `scripts/gen_strengthenings.py` |
| `bond_ce.json` / `bond_bonus_svt.json` | 羁绊礼装 / 羁绊加成达标名单 | `scripts/gen_bond_ce.py` / `gen_bond_bonus_data.py` |
| `traits.json` | 特性索引 + 每个特性的从者成员/职阶（`schema_version=1`）| `scripts/gen_trait_stats.py` |
| `tokou.json` | 特攻从者 + 攻击来源 + 特攻目标集合（`schema_version=1`）| `scripts/gen_tokou_overview.py` |
| `material_drops.json` | 道具 CN/JP 名称（CN 优先、`farmable` 标记、起止时间 `started_at/ended_at`）+ JP 常驻自由本/白纸化地球/常驻戴冠战/最近一年（含当前与未来）活动本掉落样本、CN 地图地点、推荐等级、掉落排序元数据与敌人简略配置（`schema_version=1`，见 `rules/material_drops.md`）| `scripts/gen_material_drops.py` |
| `official_announcements.json` | 官网公告清洗后的活动/维护/卡池：`events`（`kind=event/maint`）与 `gacha`，含标题/原文/起止日期/横幅/来源，只保留最近一年（`schema_version=1`，见 `rules/official_announcements.md`）| `scripts/fetch_official_announcements.py` |
| `artifacts_meta.json` | 每个产物的条数/时间戳/哈希（对账用）| 各生成脚本 / `gen_machine_data.py` |
| `voices.json` | 从者召唤台词（CN 优先，JP 补缺；`schema_version=1`）| `scripts/gen_db_contracts.py` |
| `bond_bonus.json` | 羁绊加成礼装条件与达标名单（含职阶限定 3 张；`schema_version=1`）| `scripts/gen_db_contracts.py` |
| `bondce.json` | 从者 → 羁绊加成礼装反查（供 FGOUID `card/bondce.json`；`schema_version=1`）| `scripts/gen_db_contracts.py` |
| `events_gacha.json` | 旧 `events` / `gacha` 表（canonical MD + raw banner/UP 回填；`schema_version=1`）| `scripts/gen_db_contracts.py` |
| `servant_dates.json` | 从者国服/日服首次可获取日期与 wiki 资料最近更新时间（`schema_version=1`，见 `rules/servant.md`）| `scripts/servant_dates.py` |
| `servants_base.json` | 基础从者表（canonical MD 解析；别名已按正式名/cno 过滤；含 `cn_release_at` / `jp_release_at` / `jp_release_estimated` / `updated_at`；`schema_version=1`）| `scripts/gen_db_contracts.py` |
| `craft_essences.json` | 礼装基础表（名/日文名/星级/COST/类型/效果/国服进度；`schema_version=1`）| `scripts/gen_db_contracts.py` |
| `ce_details.json` | 礼装详情（卡面/未破满破效果/ATK/HP/获取途径/解说；`schema_version=1`）| `scripts/gen_db_contracts.py` |
| `mystic_codes.json` | 御主礼装（技能表/图标/立绘/解说；`schema_version=1`）| `scripts/gen_db_contracts.py` |
| `alias_exceptions.json` | 别名清理例外（`keep`；FGOUID `fix_default_aliases.py` 使用；`schema_version=1`）| `scripts/gen_db_contracts.py` |

规则：
- 各产物由对应生成脚本产出，并登记到 `sync_all.py` 按顺序执行；`artifacts_meta.json` 由生成脚本 / `gen_machine_data.py` 更新；
- 每日同步由 `scripts/daily_sync.py` 负责：20:00 运行 `sync_all.py` 并把 `entities/data/references` 提交为 `data: 每日同步 YYYY-MM-DD`、推送 `main`；FGOUID 只消费已推送的 `main`（`HEAD == origin/main` 且数据路径干净）；失败标记/告警/补跑见脚本 docstring 与 FGOUID `docs/MAINTENANCE.md`；
- 条数比上次少 10% 以上视为异常（抓空保护），需 `--force` 才覆盖；
- `raw/` 只是本地缓存，**不作为契约**；契约只看 `data/*.json`。

## 主要脚本

| 脚本 | 作用 |
|------|------|
| `scripts/sync_all.py` | 一键同步入口（raw → canonical → data 契约；默认跳过卡池，`--with-gacha` 开启） |
| `scripts/daily_sync.py` | 每日 20:00 同步 + 仅提交推送 `entities/data/references` 到 `main`；失败补偿 `--retry-if-failed`（20:35/20:50/21:05/21:20）；FGOUID 只读取已推送的 `main` |
| `scripts/servant_dates.py` | 从者实装日期与资料最近更新时间（Atlas 卡池/活动、Mooncell 卡池、主线章节日期 + 覆盖） |
| `scripts/gen_canonical_servants.py` | 从者 MD（raw → 单文件双语/进度） |
| `scripts/gen_canonical_ce.py` | 礼装 MD（raw → 单文件双语/进度） |
| `scripts/gen_canonical_events.py` | 活动 MD（raw → 单文件双语/档期） |
| `scripts/gen_references.py` | 资料/语音 references（按 ID，中/日分段） |
| `scripts/gen_servant_cards.py` | 从者卡机器契约 `data/servant_cards.json`（JP-only 额外生成 `CN_TL`） |
| `scripts/gen_servant_materials.py` | 从者素材需求契约 `data/servant_materials.json`（灵基再临/技能/追加技能阶段 + QP） |
| `scripts/gen_jp_translations.py` | JP-only 从者中文试译：人工/术语记忆库(官方 CN/JP 对齐)/离线 AI 补全 + 结构校验；默认 `--no-ai` 可重复同步，`JP_TRANSLATION_AI=1` 才在同步时调用 AI |
| `scripts/jp_translation.py` | 试译基础设施：hash、人工覆盖(`overrides/jp_servant_translations.json`)、缓存、TM/术语、校验、MD/卡片展示替换（规则见 `rules/jp_translation.md`）|
| `scripts/gen_trait_stats.py` | 从者特性反向索引 MD + `index.md` + `data/traits.json` |
| `scripts/gen_tokou_overview.py` | 特攻一览/万物特攻 MD + `data/tokou.json` |
| `scripts/fetch_servants.py` | 国服从者增量拉取 |
| `scripts/fetch_jp_servants.py` | 日服从者**全量**补全（日文名/宝具名/技能名数据源，2026-11 起） |
| `scripts/generate_ce.py` | 礼装 raw 刷新（MD 由 gen_canonical_ce 生成） |
| `scripts/gen_bond_ce.py` | 羁绊加成礼装归属索引（纯本地，生成 `entities/bond-ce/`） |
| `scripts/fetch_events.py` | 活动增量同步（只落 raw） |
| `scripts/fetch_official_announcements.py` | 官网公告抓取/清洗为 `data/official_announcements.json`（活动/维护/卡池，最近一年；`--check` 只校验现有契约） |
| `scripts/gen_db_contracts.py` | 生成 FGOUID DB 契约：`voices` / `bond_bonus` / `bondce` / `events_gacha` / `servants_base` / `craft_essences` / `ce_details` / `mystic_codes` / `alias_exceptions`（从 raw、canonical MD、entities/bond-ce、overrides）|
| `scripts/fetch_mooncell_gacha.py` | 卡池（从 Mooncell 爬取；根目录单文件） |
| `scripts/sync_command_codes.py` | 指令纹章 |
| `scripts/sync_mystic_codes.py` | 御主礼装 |
| `scripts/sync_items.py` | 道具 |
| `scripts/gen_material_drops.py` | 素材掉落契约（Atlas JP 自由本 phase + CN/JP 道具名，生成 `data/material_drops.json`）|
| `scripts/sync_campaigns.py` | 特殊奖励时段（CN 已公告 + JP 未来一年预估） |
| `scripts/rebuild_servants_id.py` | 从者 ID 映射重建 |
| `scripts/audit_servants.py` | 从者 raw 审计（字段完整性抽查） |
| `scripts/servant_card_parser.py` | 从者卡数据解析器（canonical MD → 模型 JSON；供 `gen_servant_cards.py` 生成契约，不做渲染） |

## 维护者本地环境

本仓库的同步/生成脚本和回归测试使用 Python 3.10+；`.venv/bin/python` 是文档示例里用的解释器。

```bash
cd <本仓库>
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
# 本机 cron 实际通过 PYTHONPATH 使用 ~/fgo/.deps，升级依赖时两边都要更新：
#   pip install --target ~/fgo/.deps --upgrade --no-deps fgo-api-types==2027.1.1.14.1.54
# fgo-api-types 2027.1.1.14+ 使用 Python 3.13 的 Enum._add_alias_；generate.py
# 在导入前补了 Python 3.12 兼容垫片，requirements 保持该版本时无需另装 Python。
# 纯本地回归（不依赖 raw）：
FGO_WIKI="$PWD" .venv/bin/python -m unittest scripts.test_material_drops
FGO_WIKI="$PWD" .venv/bin/python -m unittest scripts.test_official_announcements
FGO_WIKI="$PWD" .venv/bin/python -m unittest scripts.test_daily_sync
FGO_WIKI="$PWD" .venv/bin/python -m unittest scripts.test_db_contracts
FGO_WIKI="$PWD" .venv/bin/python -m unittest scripts.test_gacha_probability
# 从者素材需求契约回归（示例从者需要 raw/）：
FGO_WIKI="$PWD" .venv/bin/python -m unittest scripts.test_servant_materials
# 从者资源值回归（需要 raw/ 下已有从者数据）：
FGO_WIKI="$PWD" .venv/bin/python -m unittest scripts.test_generate_resources
# 卡池可获得从者契约回归（需要 raw/ 与 overrides/）：
FGO_WIKI="$PWD" .venv/bin/python -m unittest scripts.test_gacha_ids
# 契约/数据产物校验（不联网）：
FGO_WIKI="$PWD" .venv/bin/python scripts/gen_material_drops.py --check
FGO_WIKI="$PWD" .venv/bin/python scripts/gen_servant_materials.py --check
FGO_WIKI="$PWD" .venv/bin/python scripts/fetch_official_announcements.py --check
```

- `raw/`、`cache/`、`.venv/` 不入库；新环境先用 `scripts/sync_all.py` 拉取（或从备份恢复 raw）。
- 维护者完整流程见 FGOUID `docs/MAINTENANCE.md` 与 `docs/RELEASE.md`。

## 渲染边界

卡片/技能卡/宝具卡等图片渲染与素材库由 FGOUID 维护；本仓库只提供数据、MD 与 `data/*.json` 契约，不包含出图脚本或渲染素材。

## 开源协议

本知识库采用 [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/deed.zh-hans) 协议开源。可以自由使用、修改、分享，但需署名、非商业用途、以相同协议共享。

游戏素材（图片、立绘、图标等）版权归 TYPE-MOON / FGO PROJECT 所有，不随本仓库协议授权。

## 致谢

- 感谢 [Atlas Academy](https://atlasacademy.io) 维护的游戏数据 API，本知识库的主体数据来自这里
- 感谢 [Mooncell](https://fgo.wiki) 社区的整理工作，活动开放条件、卡池信息等补充数据参考于此（遵循 CC BY-NC-SA 4.0 协议）
- 感谢 TYPE-MOON / FGO PROJECT 创造了这款游戏
