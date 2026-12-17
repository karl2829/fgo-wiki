# 特攻（tokou）生成规则

> 适用范围：`entities/tokou/`（人读清单）与 `data/tokou.json`（机器契约）。
> 生成脚本：`scripts/gen_tokou_overview.py`。规则变化必须同提交更新本文件与 `SCHEMA.md`。

## 1. 数据源与判定总则

- 主数据：`raw/servants/{CN,JP}/<内部ID>.json`；CN 优先，JP 只补 CN 没有的从者（`jp_only`）。
- 收录范围与特性一致：canonical 从者集合（`entities/servants/<id>.md`，489 位），
  不含 `collectionNo <= 0` 的隐藏 raw 占位；含 JP 先行与不可获得/NPC。
- **只从技能（`skills`、`classPassive`、`appendPassive`）与宝具（`noblePhantasms`）的结构化 `functions` 判定，不解析从者 MD 的展示文本**；`extraPassive` 是活动加成，不算特攻。
  同一技能 `num` 取 `priority` 最高版本；多套技能/宝具全部保留；旧强化版本不计入当前态。
- 特攻目标 ID 必须来自 raw 的 trait/condition/buff 映射；无法核实的 ID 标为 `unknown`，
  不猜、不补人名。`unknown` 目标在契约中保留 id/可读名，但 `servants=[]`。

## 2. 从者特攻判定

一、**宝具伤害特攻**

- `functions[].funcType` 属于
  `damageNpIndividual`、`damageNpIndividualSum`、`damageNpStateIndividualFix`、
  `damageNpAndOrCheckIndividuality`。
- 目标 ID：优先 `svals[0].TargetList`，否则取 `svals[0].Target`；
  `Target=0` 且无 `TargetList` 表示自身状态计数，不算特攻对象。
- 例：Archetype：Earth 的宝具目标 `alignmentChaotic`（混沌）。

二、**技能/宝具付与的状态特攻**

- `functions[].buffs[].type` 属于
  `upDamage`、`upDamageIndividuality`、`upDamageIndividualityActiveonly`；
  目标 ID 取 buff 的 `tvals` / `ckOpIndv`。
- 排除卡牌性能/自强化计数等非敌方目标（如 `cardArts`、`faceCard`、`Target=0`）。
- 例：紫式部（术）技能给己方「对〔混沌〕/〔善〕特攻状态」，宝具对〔魔性〕特攻；
  迦摩（复仇者）技能给自身「对〔爱炎〕特攻状态」，宝具对〔魅惑〕状态特攻；
  千子村正职阶技能「当代不吉」对〔王〕特攻，Kazuradrop 职阶技能「同属嫌恶」对〔樱系列系〕特攻。

三、**目标分组与归一**

- 每个效果的目标 ID 归一为稳定 target key；一个效果里 raw detail 为组合条件的，
  合成一个组合目标（成员取并集，标签沿用中文 detail，如「蛇、龙」「神性与死灵与恶魔」）。
- 目标的 `kind`：
  - `trait`：在 `entities/traits/` 有特性页；
  - `condition`：属性/性别/职阶/七骑士/从者/人类/组合条件等，不在特性索引；
  - `state`：毒/灼伤/诅咒/魅惑/爱炎/无法行动/技能封印等战斗状态；
  - `unknown`：无法从现有映射核实的 id（保留 `#id`/detail 文本，不编造名单）。
- 对 `trait`/`condition`：按 `rules/traits.md` 的同一套成员集合逻辑（任一形态拥有即算）
  解析 `servants`；原始 target id → key 的映射维护在脚本的 `TARGET_*` 表。
- `state`/`unknown`：`servants=[]`；`note` 写明「状态特攻，无固定从者列表」或「目标未核实」。

## 3. 多重特攻与万物特攻

- **多重特攻**：同一从者在当前技能/宝具中拥有 **2 个及以上不同的目标组**；
  契约字段 `multiple=true`。例：紫式部（术）：混沌、善、魔性。
- **万物特攻（特殊分类）**：
  - 由人工维护名单 `overrides/tokou_universal.json` 决定，**不由脚本自动推断**；
  - 入榜条件：该从者有 `state` 类特攻目标，且自身的技能/宝具能对任意敌人施加该状态
    （以 raw 技能/宝具效果核对）；名单条目写 `servant_id`、`state_keys` 与 `note`；
  - 脚本校验每个条目：从者存在、状态 target key 确实出现在其当前技能/宝具，且目标为 `state`；
    校验失败直接报错，不静默生成；技能/宝具来源由脚本从 `attacks` 自动列在 MD/契约中；
  - 例：迦摩（复仇者）的〔爱炎〕/〔魅惑〕状态特攻；
  - 生成 `entities/tokou/万物特攻.md` 与 `data/tokou.json` 的 `universal=true`。
- 同时满足时，`universal` 是特殊分类；展示标签见 FGOUID 模块文档（万物优先于多重）。

## 4. 输出

### 4.1 `entities/tokou/特攻一览.md`

- 顶部：统计范围、口径、特攻从者数（CN/JP-only）、礼装/纹章数（现有统计保留）。
- 「从者特攻」按图鉴编号排列，每个从者：

```markdown
### #237 紫式部

- 标签：多重特攻
- 技能「紫式部日记 B++」：〔混沌〕、〔善〕
- 宝具「源氏物语·葵·物之怪」：〔魔性〕
```

- JP 先行加 `*`；没有特攻的从者不出现；数据来源页脚保留。

### 4.2 `entities/tokou/万物特攻.md`

```markdown
# 万物特攻

> 特殊分类：状态特攻可由自身施加给任意敌人；名单人工核对，不自动推断。

### 迦摩（复仇者）#321

- 目标：〔爱炎〕（技能「盛夏之海的魔罗」）、〔魅惑〕（宝具「持爱而至，恋夏也」）
- 备注：状态由技能/普通攻击付与，可对任意敌人触发特攻。
```

- 生成物，不手改；更新时只改 `overrides/tokou_universal.json` 并重跑脚本。

### 4.3 机器契约 `data/tokou.json`

- 由脚本生成，`schema_version = 1`，不手改；顶层字段：
  `schema_version`、`generated_at`、`source`、`count`、`counts`、`items`、`targets`。
- `items` 以内部 ID 为键；每项：

```json
{
  "id": "504200",
  "name": "紫式部",
  "name_jp": "紫式部",
  "collection_no": 237,
  "class": "caster",
  "class_cn": "魔术师",
  "class_rank": 5,
  "jp_only": false,
  "multiple": true,
  "universal": false,
  "universal_states": [],
  "universal_note": "",
  "attacks": [
    {"source": "skill", "title": "紫式部日记 B++", "target_groups": ["alignmentChaotic", "alignmentGood"]},
    {"source": "np", "title": "源氏物语·葵·物之怪", "target_groups": ["demonic"]}
  ],
  "target_groups": ["alignmentChaotic", "alignmentGood", "demonic"]
}
```

- `attacks[].source`：`skill`（含 `classPassive`/`appendPassive`）或 `np`；`target_groups` 为归一组 key。
- `items` 的 `universal=true` 时，`universal_states` 为人工名单确认的状态键，`universal_note` 为备注；普通条目为 `[]`/空串。
- `targets` 以 target key 为键；每项：
  `key`、`name`、`kind`、`count`、`servants`、`note`；`servants` 字段同 `rules/traits.md`
  （`id`/`collection_no`/`name`/`class`/`class_cn`/`class_rank`/`jp_only`/`note`），
  仅在 `trait`/`condition` 有值，`state`/`unknown` 为空。
- 生成后更新 `data/artifacts_meta.json` 的 `tokou.json` 条目；条数骤降保护沿用现有口径。

## 5. 生成流程与验证

```bash
cd /home/user/fgo-wiki
FGO_WIKI=/home/user/fgo-wiki python3 scripts/gen_tokou_overview.py
```

- 生成 `entities/tokou/特攻一览.md`、`entities/tokou/万物特攻.md`、`data/tokou.json`。
- 必须核对样例：
  1. Archetype：Earth（2300500）→ 宝具目标 `alignmentChaotic`（混沌）；
  2. 迦摩（复仇者，1101100）→ 技能 `burningLove`（爱炎）+ 宝具 `buffCharm`（魅惑），`universal=true`；
  3. 吉娜可·加里吉利（2300300）→ 技能目标 `alignmentLawful`（秩序）；
  4. 紫式部（术，504200）→ `alignmentChaotic`、`alignmentGood`、`demonic`（魔性），`multiple=true`；
  5. 每个 target 的 servant 列表与 `data/traits.json` 同名 target 一致（若该 target 是特性）；
  6. `unknown` 目标不为空时必须在 TODO/备注里列出，不伪造成员；
  7. 职阶技能样本：千子村正（104900）→ `king`（王）；Kazuradrop（1001800）→ `sakuraSeries`（樱系列系）。
