# FGO 知识库 Schema（无区服 canonical）

> 2026-12-15 收尾版。`entities/` 里只有实体，没有 CN/JP 目录；中文/日文是字段，
> 国服实装状态是进度。FGOUID 等下游只读 `data/*.json` 契约，不直接连 API。

## 数据流

```
raw/servants/{CN,JP}/<id>.json
        │
        ├─ scripts/gen_canonical_servants.py ──► entities/servants/<id>.md（人看 + 可解析）
        ├─ scripts/gen_references.py ──────────► references/lore|voices/<id>.md
        ├─ scripts/gen_trait_stats.py ─────────► entities/traits/* + data/traits.json
        ├─ scripts/gen_tokou_overview.py ──────► entities/tokou/* + data/tokou.json
        └─ scripts/gen_servant_cards.py ───────► data/servant_cards.json（机器契约）

raw/craft-essences/{CN,JP}/<id>.json ─► scripts/gen_canonical_ce.py ─► entities/craft-essences/<id>.md
raw/events/{CN,JP}/<id>.json         ─► scripts/gen_canonical_events.py ─► entities/events/<id>.md
raw/gacha/gacha_raw.json             ─► scripts/gen_gacha_md.py ─► entities/gacha/<id>.md
```

- `raw/` 是重新拉取的缓存（gitignore），不是给人类阅读的实体；
- `entities/*.md` 是 canonical 实体，**禁止再出现 `entities/*/CN|JP` 目录**；
- 1★/2★ 礼装默认只保留在 `raw/` 和 `data/ce_names.json`；仓库已有 10 份历史低星 MD 保留，不再新增。

## 从者 MD：`entities/servants/<内部ID>.md`

```markdown
# 中文名｜日文名

> **图鉴编号**: 309 | **职阶**: ... | **星级**: ★★★★★
> **国服实装**: ✅ 已实装（2018-06-18）
> **日服实装**: 2017-05-01
> **最近更新**: 2026-12-30

## 基础
- 中文名：...
- 日文原名：...
- 属性 / 阵营 / 性别：...
- 编队消耗 / 卡池：...
- 特性：...
- 指令卡：...

## 数值
（只一份；数值差异写进 `## 待核查`）

## 持有技能
### 中文名 B｜日文名 B
- 中文说明：...
- 日文说明：...
- 充能：...
- 国服：✅ 已实装 / ❌ 未实装
- 强化历史：...

#### 数值（国服现行）
| Lv.1 | ... | Lv.10 |

## 宝具
（同上：中文/日文 + 数值）

## 职阶技能 / 追加技能
### 中文
...
### 日文
...

## 资料 / 语音
- **画师**: ...
- **完整资料**: [[资料/<内部ID>]]
- **完整语音**: [[语音/<内部ID>]]

## 视觉资源（日服优先）
...

## 材料需求
（材料名带日文名称列）

## 进度
| 项目 | 国服状态 | 备注 |
|---|---|---|
| 从者实装 | ✅ 已实装 | |
| 技能强化本 | ❌ 未实装 | 名称（参考上线日期）|

## 待核查
（CN/JP 数值差异时出现）
```

规则：

- 技能/宝具按 raw 的 `id` / `priority` 对齐；强化前/后都保留；
- 数值、材料、图标只存一份，差异进 `## 待核查`；
- 国服未实装用 `❌`，不编日期；缺失写「未知」；
- 800100 玛修手工维护，生成器跳过。

- `国服实装`/`日服实装` 记首次可获得的日期（不是玩家个人图鉴登记时间，也不是首次被做成卡池 UP 的日期）；无可靠来源时国服写「未知」或未实装，日服写「未知」；日服日期由国服档期回推时加「约」；
- `最近更新` 是 wiki 从者资料最后一次 CN/JP raw 同步或内容变更的日期（无记录写「未知」）；`servant_dates.json` 保存同一口径，`servants_base.json` 从 MD 解析出 `cn_release_at` / `jp_release_at` / `jp_release_estimated` / `updated_at`。

## 礼装 MD：`entities/craft-essences/<内部ID>.md`

- 标题 `中文名｜日文名`，页首 `**国服实装**`；
- `## 基础`、`## 数值`、`## 技能效果`（`### 中文`/`### 日文`）、
  `## 解说`（`### 中文`/`### 日文`）、`## 进度`；
- 日文数据缺失时只写中文段；日文名可用 `data/ce_names_jp.json` 回填；
- 索引 `entities/craft-essences/index.md` 为单表：ID / 中文名 / 日文名 / 稀有度 / 国服状态。

## 活动 MD：`entities/events/<ID>.md`

- 同一 ID 一份；`## 基础`、`## 档期`（国服/日服两列）、
  其余章节按 `### 中文` / `### 日文` 分段、`## 进度`；
- 只有国服 raw / 只有日服 raw 时对应列写 `—`；
- 国服未实装也列出，标 `❌ 未实装`。

## 卡池 MD：`entities/gacha/<ID>.md`

- 卡池 CN/JP ID 不同的按 ID 各存一份，不跨区硬合并；
- 页首两行：

```markdown
> **国服实装**: ❌ | **日文数据**: ✅
> **ID**: ... | **类型**: ... | **状态**: 未来 ⚠预估 | **区服**: JP（未来视）
```

- 汇总：`未来视.md`（国服未来一年预测）、`expired_gacha.md`（过期池）；
- 卡池页脚数据来源 Mooncell。

## references

- `references/lore/<内部ID>.md`、`references/voices/<内部ID>.md`：
  **一个文件内 `## 中文` / `## 日文` 两段**，文件名用内部 ID，避免同名覆盖；
- `references/skills/{class,append}/<技能>.md`：一个文件内 `## 中文` / `## 日文` 两段；
  技能名用中文名（JP-only 用日文名），`skills_jp/` 已并入并删除；
- 从者 MD 用 `[[资料/<内部ID>]]`、`[[语音/<内部ID>]]` 链接。

## 特性 MD：`entities/traits/`

- `index.md`：脚本生成，列出全部特性与命中从者数；**不得手改**，计数必须与特性文件一致。
- `特性：<显示名>.md`：`## 特性分布`（职阶计数）+ `## 持有该特性的从者`
  （按固定职阶顺序，成员 `名称(#图鉴编号)`，日服先行带 `*`，部分形态带 `[仅部分形态:...]`）。
- 头部：`特性名`、`key`、可选 `别名`、`持有该特性的从者数`（canonical 489 口径，含 JP 先行与不可获得/NPC）。
- 特性范围、组合特性与 Mooncell 补充见 `rules/traits.md`；不会为属性/性别/职阶等结构性条件生成特性页。

## 特攻 MD：`entities/tokou/`

- `特攻一览.md`：按图鉴编号列当前有特攻的从者；每条给出当前技能/宝具名与目标；
  有 `多重特攻` / `万物特攻` 标签；JP 先行带 `*`。
- `万物特攻.md`：特殊分类；由 `overrides/tokou_universal.json` 人工名单生成，
  列状态目标、来源技能/宝具与备注；不自动推断。
- 数据来源与判定见 `rules/tokou.md`；不解析从者 MD 展示文本。

## data/*.json 机器契约

| 文件 | 内容 |
|---|---|
| `data/servant_cards.json` | 从者卡模型，`items[id].regions.CN/JP` 两个投影；JP-only 另有可选 `regions.CN_TL` 中文试译投影（`translated: true`，不伪造 `regions.CN`）；玛修手工注入 |
| `data/servant_materials.json` | 从者素材需求（灵基再临/技能强化/追加技能强化）：每阶段 `qp` + `items[]`；逐字段 CN 优先/JP 回退（`schema_version=1`，见 `rules/servant_materials.md`）|
| `data/jp_translation_cache.json` | JP-only 试译缓存（`entries` 为 raw 稳定字段，`display` 为展示补译；人工覆盖文件独立且优先）|
| `data/servant_cno.json` | 内部 ID → 图鉴编号 |
| `data/ce_names.json` | 礼装 ID → 名称（含 1~2★） |
| `data/ce_names_jp.json` | 礼装 ID → 日文名 |
| `data/ce_regions.json` | 礼装 ID → 国服/日服名称（FC 校验用） |
| `data/ascension.json` | 按灵基的阵营/副属性/特性 |
| `data/strengthenings.json` | 待强化清单与日期 |
| `data/bond_ce.json` / `bond_bonus_svt.json` | 羁绊礼装 / 加成达标名单 |
| `data/traits.json` | 特性索引 + 每个特性的从者成员/职阶（`schema_version=1`，见 `rules/traits.md`）|
| `data/tokou.json` | 特攻从者 + 攻击来源 + 目标集合（`schema_version=1`，见 `rules/tokou.md`）|
| `data/gacha_ids.json` | 卡池 ID → 名称/货币类型/时间/`featured`（UP 从者）/可选 `available`（特殊池官方召唤对象从者，见 `rules/gacha.md`）|
| `data/gacha_probability.json` | 全局抽卡概率与保底规则（基础/UP 概率、10 连=11 抽、330 抽保底、福袋/友情点；不按卡池 ID 存；`schema_version=1`，见 `rules/gacha_probability.md`）|
| `quests.json` / `shops.json` | 关卡名 / 商店名 |
| `data/material_drops.json` | 道具 CN 名称优先（含 `farmable`、Atlas 起止时间 `started_at/ended_at`）+ JP 常驻自由本/白纸化/常驻戴冠战/最近一年（含当前与未来）活动本掉落与敌人简略配置（`schema_version=1`，见 `rules/material_drops.md`）|
| `data/official_announcements.json` | 官网公告清洗后的活动/维护（`events`，`kind=event/maint`）与卡池（`gacha`）；标题/原文/起止日期/横幅/来源，只保留最近一年（`schema_version=1`，见 `rules/official_announcements.md`）|
| `data/artifacts_meta.json` | 产物条数/时间戳/哈希（对账） |

`data/*.json` 通常由脚本生成，不手改；**例外**：`data/gacha_probability.json` 为人工维护的全局规则契约（带 `sources`/`verified_at`，不按卡池复制），见 `rules/gacha_probability.md`。契约变更必须同步 FGOUID 消费端与模块文档。


## 素材掉落契约（`data/material_drops.json`，2026-12-19）

> 完整生成规则、字段与验收见 [`rules/material_drops.md`](rules/material_drops.md)。

- 用途：FGOUID `fgo素材 <素材名>` 的本地素材→常驻自由本高效率索引；FGOUID 运行期不联网查掉落。
- 数据来源：Atlas `nice/JP/quest/{quest_id}/{phase}` 的 `drops`（Rayshift 玩家样本）与 `stages`（敌人简略配置）；收录普通常驻自由本（`cat=free`）、白纸化地球常驻自由本（`cat=white_paper`，war 401 且 `afterClear=repeatLast`）和常驻冠位戴冠战（`cat=crown`，冠位研鑽戦永久版本）；每个 quest 只取最新/常驻 phase。物品名取 Atlas `export/CN/nice_item.json`，CN 无此道具时回退 JP 名并记录 `name_region=JP`；只有出现在收录副本掉落中的道具 `farmable=true`。
- 结构：`schema_version=1`、`generated_at`、`source`、`counts`（含 `categories`：free/white_paper/crown/event）、`items`（id → name/name_jp/name_region/type/icon/background/drop_priority/priority/farmable）、`quests`（quest 级 category/名称/AP/`consume_type`/`consume_items`/phase/`enemies`/`spot_cn`/`event_*`/`recommend_lv`/drops）。普通 free 为 `consume_type=ap`；白纸化与常驻戴冠战为 `apAndItem` + `consume_items=[{item_id:49, amount:1}]`（风暴罐×1）。推荐等级存 `recommend_lv`（Atlas `recommendLv` 原文，可为空）；敌人配置按 wave 存 `{name, hp}`（JP 原文）；`spot_cn` 是 CN 地图地点（来自 CN nice_war spots；冠位戴冠战使用该 war 唯一非空 spot），空时消费端回落 `spot_jp`；「其他掉落素材」由消费端从同一 drops 取非查询道具。
- 约定：不手改；生成器失败保留旧文件；`artifacts_meta.json` 记录 count/counts/generated_at/sha256。

## 从者素材需求契约（`data/servant_materials.json`，2026-12-25）

> 完整生成规则、字段与验收见 [`rules/servant_materials.md`](rules/servant_materials.md)。

- 用途：FGOUID 公共查询 `fgo从者素材` / `fgo<从者>素材` 与个人规划 `fgo从者素材规划` / `fgo<从者>素材规划` 的本地素材需求源。
- 数据来源：`raw/servants/{CN,JP}` 的 `ascensionMaterials` / `skillMaterials` / `appendSkillMaterials`；只收录 `collectionNo > 0` 的从者。
- 口径：逐字段 CN 优先、缺失/为空时 JP 回退；阶段保持 raw 的 0–3（灵基）与 1–9（技能/追加技能）；每阶段保存 `qp` 与 `items[{id, amount, name_jp}]`；技能/追加素材表均为**单个技能**口径，下游 `再临与技能总计` 才按 `skill_count` 汇总；追加不乘 `append_skill_count`。
- 结构：`schema_version=1`、`generated_at`、`source`、`count`、`counts`（`servants`/`with_ascension`/`with_skill`/`with_append_skill`/`cn_fields`/`jp_fields`）、`items`（从者 ID → `servant_id`/`skill_count`/`append_skill_count`/`ascension`/`skill`/`append_skill`，每项含 `region`/`stages`）。
- 约定：不手改；生成器失败或条数骤降超过 10% 时保留旧文件；`artifacts_meta.json` 记录 count/counts/generated_at/sha256。

## JP-only 从者中文试译（2026-12-16）

> 完整规则、缓存字段与维护流程见 [`rules/jp_translation.md`](rules/jp_translation.md)。

- 背景：日服先行但国服未实装的从者没有 CN raw；页面/卡片仍需要可读中文。试译**不改变**「国服实装」进度：`cn_released` 仍为 0，`国服实装` 仍为 ❌。
- 分层：官方 CN raw（存在时直接使用，自动让位）> `overrides/jp_servant_translations.json`（人工/审核，优先）>
  `data/jp_translation_cache.json`（TM/AI 缓存，按当前 raw 文本 `jp_hash` 失效）> 日文回退。
- 来源：从现有 CN/JP 双语 raw 抽翻译记忆与术语；`data/jp_translation_cache.json` 中 AI 仅离线生成，可通过
  `python3 scripts/gen_jp_translations.py --apply` 补全（环境变量 `OPENROUTER_API_KEY`；`--no-ai` 只使用人工/记忆库/已有缓存）。
- 校验：保留数字/百分比、`{{...}}` 占位符、`〔〕`/`< >`、`＆/＋/+` 分隔符、换行、Markdown 标记；不保留日文假名；
  结构不一致的译文不写入；人工/缓存 hash 与当前 raw 不匹配时不生效。
- Canonical MD（`scripts/canonical_v2.py`）：
  `# 中文译名｜日文原名`；`- 中文名：…（日服试译，非官方）`；
  技能/宝具/职阶/追加技能同时保留 `中文说明（日服试译）` 与 `日文说明`；资料/语音不纳入试译（只保留 `### 日文` 原文段，不把日文标成中文）。
  试译状态显示 `国服实装 ❌ 未实装`，进度表仍按官方 CN 判断。
- 卡片契约：`data/servant_cards.json` 对 JP-only 额外给出 `regions.CN_TL`（中文试译模型，带 `translated: true`），
  `regions.JP` 保持原文；下游以 `CN` 优先、缺失时 CN_TL 兜底，并保留 JP 原文查询。
- 国服实装后：`gen_canonical_servants.py` 使用官方 CN MD，`gen_servant_cards.py` 生成 `CN` 且不生成 `CN_TL`；
  缓存中旧试译条目标记 `superseded` 保留（人工覆盖保留，清理函数可选）。
- 数据校验/缓存细节：`data/jp_translation_cache.json` 的 `entries` 按「从者 ID → 稳定字段 key」保存 `jp`/`jp_hash`/`cn`/`method`，
  `display` 保存展示残余行；`overrides/jp_servant_translations.json` 保存人工覆盖（优先于缓存/TM/AI），未通过结构校验不生效。
