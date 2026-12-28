# FGO Wiki 生成规则总索引

## 规则文件体系

| 规则文件 | 适用范围 | 核心内容 |
|---------|---------|---------|
| `rules/servant.md` | 从者 MD (`entities/servants/`) | 技能10列表格、NP/OC各5列表格、效果解析、材料表 |
| `rules/servant_materials.md` | 素材需求机器契约 (`data/servant_materials.json`) | 灵基再临/技能/追加技能素材阶段、QP、CN 优先/JP 回退、总计口径 |
| `rules/craft_essence.md` | 礼装 MD (`entities/craft_essences/`) | 效果渲染、材料表、立绘 |
| `rules/war.md` | War MD (`entities/wars/`) | 主线/自由关卡、敌人配置、掉落 |
| `rules/event.md` | 活动 MD (`entities/events/`) | 时间、商店、抽奖、加成从者、礼装 |
| `rules/mechanics.md` | 机制文档 (`entities/mechanics/`) | 13个子文档的详细生成规范 |
| `rules/traits.md` | 特性反向索引 (`entities/traits/`) + `data/traits.json` | 成员判定、组合/补充、索引与契约 |
| `rules/tokou.md` | 特攻 (`entities/tokou/`) + `data/tokou.json` | 技能/宝具特攻解析、目标集合、万物/多重特攻 |
| `rules/jp_translation.md` | JP-only 从者中文试译（CN_TL）+ 缓存/人工覆盖 | 分层、字段 key、校验、canonical/card 投影 |
| `rules/official_announcements.md` | 官网公告契约 (`data/official_announcements.json`) | 官网抓取/分类清洗/日期解析/一年保留/合并与无变化跳过/FGOUID 消费 |

---

## 核心生成原则

1. **数据来源严格限定**：所有数据必须来自本地 `~/fgo-wiki/raw/` 或 `entities/` 下的文件，不得引用互联网搜索结果或凭空编造。查不到就回复「知识库中暂无此数据」，并建议更精确的名称。
2. **无区服实体模型**：`entities/` 里**不存在 CN/JP 目录，也不存在「国服实体 / 日服实体」**。
   - 从者/礼装：一份实体 MD，中文/日文是语言字段，`## 进度` 写国服实装状态；
   - 从者 raw 的 CN/JP 两份都是语言来源，日文名、宝具名、技能名以日服为准；
   - 礼装 raw 同时保留 CN/JP 完整数据，canonical MD 写双语；低星（1★/2★）默认只进 raw/ce_names（历史 10 份保留）；
   - 活动/卡池：ID 本身跨区不同时按 ID 各存一份，国服实装/参考档期写进进度；
   - 已拉取过的数据不重复拉取（增量更新）；CN/JP 都无数据则标记为待补充
3. **只保留一份数据**：API 数据只拉取 `lore=true` 或 `_lore` 完整版，**不保留非 lore 副本**。一份数据涵盖全部字段，减少冗余和混淆。
4. **数据优先**：原始 JSON → 结构化解析 → Markdown，不硬编码
5. **表格标准化**：固定表头、固定列数、统一图标 CDN
6. **引用分离**：活动不存关卡，只引用 War；War 存完整关卡
7. **API 请求间隔**：拉取外部 API 数据时，每次请求间隔至少 **0.5 秒**，避免被限流或加入黑名单。
8. **容错优先**：字段缺失用默认值或跳过，不报错中断
9. **目录结构统一**：所有实体类型都直接放类型目录下，**禁止 `entities/*/CN|JP` 子目录**；`entities/servants|craft-essences|events|gacha/` 按内部 ID 命名。`references/lore|voices/` 按内部 ID、一个文件内中/日两段；`references/skills/{class,append}/` 也同样一个文件内中/日两段。
10. **增量生成**：单个实体独立生成，批量跑脚本
11. **增量更新标准**：所有数据类型的增量脚本统一用 `last_sync_at` + `synced_ids` 判断：
    - **卡池**：`fetch_mooncell_gacha.py` — 从 Mooncell 主页面拉新增池
    - **从者**：`fetch_servants.py`（CN 增量）+ `fetch_jp_servants.py`（JP 全量补全，2026-11 起取代 `fetch_jp_only.py`）
    - **活动**：`fetch_events.py` — 分界线 + 增量差集，只落 raw；canonical 由 `gen_canonical_events.py` 生成
    - **道具**：`sync_items.py` — 全量对比 `synced_ids` ✅
    - **御主礼装**：`sync_mystic_codes.py` — max_id 步长探测 ✅
    - **指令纹章**：`sync_command_codes.py` — state 文件跳过已同步 ✅
    - **礼装**：`generate_ce.py` — 30天内本地缓存跳过；canonical 由 `gen_canonical_ce.py` 生成
12. **卡池横幅 CDN**：当前/未来卡池的 banner 图上传至 `fgo/gacha/` 目录，CDN 路径为 `https://cdn.jsdelivr.net/gh/karl2829/fgo-images@main/fgo/gacha/{gid}.png`。新卡池获取流程：
    - 从 Mooncell 拉取 → 下载 banner → 用 `zxgpcli upload` 上传
    - `gacha_raw.json` 中 `banner` 字段使用 CDN URL
    - MD 文件中 URL 需对中文文件名进行 `urllib.parse.quote` 编码
13. **版权声明**：每个生成的 MD 文件底部必须包含：
    ```
    *数据来源: [Atlas Academy API](https://api.atlasacademy.io) | 游戏素材版权归 TYPE-MOON / FGO PROJECT 所有*
    ```
    如页面使用了 Mooncell 补充数据，额外注明：
    ```
    *部分数据参考自 [Mooncell](https://fgo.wiki)，遵循 CC BY-NC-SA 4.0 协议*
    ```
14. **特性/特攻以 raw 结构化字段为准**：特性成员按 `rules/traits.md`，特攻从技能/宝具 `functions` 判定，不解析展示文本（见 `rules/tokou.md`）；`data/traits.json`、`data/tokou.json` 为下游契约，必须由脚本生成、不手改；`万物特攻` 只认人工核对的 `overrides/tokou_universal.json`。
15. **JP-only 中文试译按 `rules/jp_translation.md`**：只处理 JP raw 存在、CN raw 缺失的从者；人工 > TM/缓存 > 离线 AI > 日文回退；不改变 `cn_released`、不伪造 `regions.CN`、资料/语音不标中文；同步默认不调 AI。

---

## 国服 / 日服进度差（底层前提，2026-11 用户定）

**国服整体落后日服约 1 年。** 这是所有「未来 / 排期 / 预估」类内容（`entities/mechanics/campaign_timeline.md`、未来视卡池、前瞻活动、JP→CN 映射）的默认基准：

- 主线剧情节点对齐最准，整体按 `日服日期 + 1 年 ≈ 国服日期` 推算。
- 中间会有跑动：个别活动/复刻提前或延后几周到一两个月，属于正常偏差，不要因此推翻 1 年这个基准（也别自行改成半年、9 个月）。
- 推算结果一律标 `⚠预估`，写成「约 X 年 X 月」；不写成确定档期。
- 国服确切日期只认官网公告（`fgo-current-events`/`game.bilibili.com/fgo/news.html`）。**公告与推算冲突时以公告为准**，推算只用于公告还没覆盖的时间段。
- 不得把「日服档期」直接当「国服档期」写进 MD；跨服映射必须走 +1 年并标注预估来源。

---

## 通用技术规范

### 素材库优先（2026-11 定）

**出图一律先读本地 `assets/`，缺失才回退下载**；索引与分层见 `assets/README.md`。

| 素材 | 本地路径 | 兜底来源 |
|---|---|---|
| 职阶图标 | `assets/classes/{职阶}_{gold\|silver\|bronze}.png` | 无（fgo-images 已弃用） |
| 指令卡 | `assets/cards/{quick,arts,buster}.png` | Atlas `Servants/Commands/icon_card_*.png` |
| 星级 | `assets/stars/{1..5}star.png` | 无 |
| 技能图标 | `assets/skills/{icon_name}.png` | Atlas `SkillIcons/{icon_name}.png` |
| 道具图标 | `assets/items/{item_id}.png` | Atlas `Items/{item_id}.png` |
| 主角头像/人物像 | `assets/masters/face_{equip\|image}XXXXX.png`、`figure_equipXXXXX.png` | Atlas `MasterFace/`、`MasterFigure/`（CN 优先，JP 兜底） |
| 从者立绘/头像/宝具卡图/羁绊礼装 | `assets/servants/`（本地缓存，不入库） | Atlas `CharaGraph` / `Faces` / `Servants/Commands` / `Items` |

- 批量获取：`scripts/fetch_assets.py`（`--icons/--skills/--items/--masters/--servant ID/--all-servants`）；主角素材清单取自 `assets/ui/AssetStorage_JP.txt` 的 `MasterFace/`、`MasterFigure/`
- MD 内图标引用已改相对路径（`../../../assets/...`），不再写 CDN
- `cdn.jsdelivr.net/gh/karl2829/fgo-images` **已弃用**，不要新增引用；卡池 banner 是唯一例外（待本地化）

### 格式化函数签名
```python
format_val(v, func_type) -> str          # 数值→百分比/纯数字
format_np_effects(np_data) -> str        # 宝具效果→表格
format_skill_detail(sk, icon) -> str     # 技能→10列表格
mat_table(title, mats, ...) -> str       # 材料表+总计表
format_ce_effects(ce_data) -> str        # 礼装效果
```

### 百分比格式化规则
| funcType | 除数 | 示例 |
|----------|------|------|
| damageNp / damageNpIndividual | 10 | 4000 → 400% |
| gainNp | 100 | 2750 → 27.5% |
| gainStar | 0 (原始) | 15 → 15 |
| addStateShort / addState / 其他 | 10 | 300 → 30% |

- 整数不显示小数：`30%` 不 `30.0%`
- 保留 1 位小数：`27.5%`
- 跳过标志位：`addStateShort` 中 Value < 5 视为标志位，不显示

---

## 目录结构约定

```
fgo-wiki/
├── entities/
│   ├── servants/            # 从者 MD（按内部 ID 命名，单文件双语）
│   ├── craft-essences/      # 礼装 MD（按内部 ID 命名）
│   ├── events/              # 活动 MD（按 ID 命名）
│   ├── gacha/               # 卡池（按 ID 命名 + expired_gacha 汇总）
│   ├── items/               # 道具 MD（按 item ID 命名，未分服）
│   ├── command-codes/       # 指令纹章（未分服）
│   ├── mystic-codes/        # 御主礼装（未分服）
│   ├── mechanics/           # 机制文档（未分服）
│   ├── traits/              # 特性反向索引（特性：*.md + index.md，按职阶）
│   ├── tokou/               # 特攻一览 + 万物特攻（技能/宝具解析）
│   ├── bond-ce/             # 羁绊加成礼装归属索引
│   └── wars/                # War MD（按 War ID 命名）
├── references/              # lore/voices：{id}.md 内中/日两段
├── raw/                     # 原始 API JSON（gitignore，可重新拉取）
│   └── {类型}/{CN,JP}/{id}.json  # 仅原始抓取缓存，不是实体维度
├── assets/                  # 出图素材（classes/ 职阶图标、external/ 网图索引）
├── scripts/                 # 同步、生成、审计脚本
├── card-render/             # 从者卡出图管线（pytakumi，规则见 card-render/RULES.md）
├── references/              # 从者语音、资料、技能引用
├── data/                    # 映射表、翻译表、同步状态
├── rules/                   # 各实体类型的生成规则
├── overrides/               # 人工修正/核验名单（tokou_universal.json 等）
├── generate.py              # 从者 MD 主生成脚本
├── RULES.md                 # 本文件（规则总索引）
├── SCHEMA.md                # 数据结构说明
└── README.md                # 项目说明
```

---

## 关键实现细节

### 宝具效果渲染顺序
1. 先发 Buff（伤害前生效）→ 独立描述 + 表格
2. NP 升级效果表（Lv.1-5）
3. OC 效果表（OC1-5，Correction/Value 双模式）
4. 后发效果（NP 增加等）→ 描述 + 单值

### 技能效果拆分
- `detail` 字段按 `＆` `＋` `▲` 分割
- 每个子效果独立 10 列表格（Lv.1-10）
- 固定值（10级无变化）只显示文字

### 材料表格式
| 阶段 | QP | ID | 图标 | 道具名称 | 数量 |
|------|-----|----|------|----------|------|

**总计表**（每类单独）：
| ID | 图标 | 道具名称 | 总数 |
最后行：`| — | — | **QP** | **{total_qp:,}** |`

### Mooncell 数据补完
- 活动开放条件、加成从者、礼装、评价：API 缺失时抓 Mooncell
- 礼装 ID 从 `礼装{NUM}.jpg` 提取

---

## 更新维护清单

- [ ] 新增从者 → 跑 `python3 scripts/gen_canonical_servants.py --ids <id>` 与 `python3 scripts/gen_references.py` → 检查 NP/技能表格 → **重跑 `scripts/gen_trait_stats.py` 更新 `entities/traits/`、`index.md`、`data/traits.json`**
- [ ] 新增从者/礼装/纹章，或从者技能/宝具变化 → 重跑 `scripts/gen_tokou_overview.py` 更新 `entities/tokou/` 与 `data/tokou.json`；万物特攻人工名单见 `overrides/tokou_universal.json`
- [ ] 新增活动 → 跑 `python3 scripts/gen_canonical_events.py` → 检查商店/抽奖/加成从者 → **检查商店是否存在灵衣兑换权限，若存在则把对应从者更新到 `entities/traits/特性：持有灵衣之人.md`**
- [ ] 新增 War → 检查主线/自由关卡、敌人配置
- [ ] 机制文档变更 → 更新对应 `mechanics/*.md` + 头部日期
- [ ] 道具 DB 更新 → 跑同步脚本 → 修复 icon 字段

---

## 常见坑位提醒

| 问题 | 解决 |
|------|------|
| Items DB icon 字段错误 | 忽略 DB icon，直接用 `{id}.png` 构造 URL |
| NP 多版本（强化前后） | 只渲染最后一个（`nps[-1]`） |
| OC 值全相等 | 不生成 OC 表 |
| 技能强化前后共存 | `get_current_skills()` 自动取最高 priority |
| Mooncell 结构变化 | 选择器用语义类名，避免位置依赖 |
| 礼装 ID 冲突 | 按 ID 命名文件，同名不同稀度共存 |

---

> 最后更新：2026-12-24 | 维护者：Mila | 规则变更：素材库新增主角头像/人物像 `assets/masters/`（Atlas `MasterFace`/`MasterFigure`，优先本地）