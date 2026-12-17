# 特性（traits）生成规则

> 适用范围：`entities/traits/`（人读反向索引）与 `data/traits.json`（机器契约）。
> 生成脚本：`scripts/gen_trait_stats.py`。规则变化必须同提交更新本文件、脚本、`entities/traits/index.md` 与 `SCHEMA.md`。

## 1. 数据源与收录范围

| 数据 | 来源 | 说明 |
|---|---|---|
| 从者特性 | `raw/servants/{CN,JP}/<内部ID>.json` 的 `traits`、`traitAdd`、`ascensionAdd.individuality.ascension/costume` | 任一形态拥有即算持有，并记录 `仅部分形态` 备注 |
| 收录从者 | canonical 从者集合 `entities/servants/<内部ID>.md` | **489 位**；含 JP 先行；不含 `collectionNo <= 0` 的隐藏 raw 占位；含不可获得/NPC |
| 特性名/别名 | `generate.py` 的 `TRAIT_NAME_CN` 与 `scripts/gen_trait_stats.py` 的 `NAME_OVERRIDES` | 中文/日文等字段只取展示名，不另造别名 |
| Mooncell 补充 | `scripts/gen_trait_stats.py::MOONCELL_SUPPLEMENT` | 只允许脚本内已核验的显式名单，并写明原因；不得按印象补人 |

CN 优先，JP 只补 CN 没有的从者（`jp_only`，带 `*` 标记）。同一内部 ID 只出一次，不按显示名合并 A/B 同名从者。

## 2. 特性集合与判定

- **常规特性**：`TRAIT_NAME_CN` 去掉结构性字段后，按原始 trait key 生成特性页。
- **组合特性**：由基础/灵基特性集合推导，允许「任一形态满足」；当前包括
  `兽科从者`、`秩序且善`、`秩序的女性`、`中立`、`混沌且七骑士`、`星之力或恶`、
  `秩序`、`善`、`恶`，并补齐 `混沌`、`中庸`（与 raw 的 alignment 对齐）。
- **显示名/别名**：`NAME_OVERRIDES` 现在含 `兽科从者`（别名 `动物特性`）、
  `魔兽型从者`（玩家俗称 `兽科`）、`性别不明（凯妮斯型）`（别名 `性别不明·凯尼斯`）；
  新增/修改别名必须改脚本并重新生成，不手改契约或 MD。
- **结构性字段不入特性索引**：性别、属性（地/人/天/星/兽之力）、职阶、七骑士/额外职阶、
  从者/人类等条件由特攻目标集合解析（见 `rules/tokou.md`），不新增 `特性：*.md`。
  若后续要把某个条件做成特性页，先改本规则与需求，不要在脚本里临时添加。
- **计数口径**：`count = len(servants)`，包含 JP 先行与不可获得/NPC；文案统一写
  「持有该特性的从者数」，不要写「可召唤从者数」。
- **缺失/未知**：没有数据就写空列表/「未知」，不补算；`MOONCELL_SUPPLEMENT` 条目必须保留来源说明。

## 3. 特性 MD（`entities/traits/`）

- 文件名：`特性：<显示名>.md`；显示名里的 `/` 替换为 `_`，文件名中的全角括号可转 ASCII 括号；
  显示名本身保持官方写法。
- `index.md`：由脚本按特性显示名生成，条目格式 `- [[<显示名>]]（N人）`；
  头部写总特性数与收录从者数。**禁止手改 `index.md` 或单个特性 MD**，计数必须与成员列表一致。
- 单个特性 MD 固定结构：

```markdown
# 特性：<显示名>

> **特性名**: <显示名> (`<key>`)
> **别名**: <别名，没有则省略>
> **持有该特性的从者数**: N
> 其中 x 名为仅日服实装（带 * 标记）

## 特性分布

| 职阶 | 数量 |
|------|------|
| 剑士 | 18 (16.1%) |

## 持有该特性的从者

### 剑士（18）

- 阿尔托莉雅·潘德拉贡(#2)
- 兰斯洛特(#121) [仅部分形态:基础]

## 备注

- 仅在存在组合判定/Mooncell 补充时输出。
```

- 按 `CLASS_ORDER` 固定职阶顺序；同职阶按图鉴编号升序；日服先行带 `*`；
  部分灵基/灵衣限定带 `[仅部分形态:...]`。
- 页脚固定 Atlas/Mooncell 来源声明；只有使用 Mooncell 补充时才附加 Mooncell 行。

## 4. 机器契约 `data/traits.json`

- 由 `scripts/gen_trait_stats.py` 生成；`schema_version = 1`；不手改。
- 顶层字段：`schema_version`、`generated_at`、`source`、`count`、`counts`、`items`。
- `items` 以稳定的 `key` 为键（trait key 或组合 key），每项：

```json
{
  "key": "dragon",
  "name": "龙",
  "aliases": [],
  "kind": "regular",
  "count": 49,
  "jp_only": 3,
  "servants": [
    {
      "id": "100100",
      "collection_no": 2,
      "name": "阿尔托莉雅·潘德拉贡",
      "class": "saber",
      "class_cn": "剑士",
      "class_rank": 1,
      "jp_only": false,
      "note": ""
    }
  ]
}
```

- `kind`：`regular` / `combo`；`servants` 排序与 MD 一致（职阶顺序 → 图鉴编号）。
- `note` 保留 `仅部分形态:...`/`Mooncell补充` 等信息；`class_rank` 为固定职阶顺序。
- 契约必须能被 FGOUID 直接用于「特性索引」和「持有某特性的从者」；下游不再重新解析 MD/raw。
- 生成后更新 `data/artifacts_meta.json` 的 `traits.json` 条目（count/counts/generated_at）；
  条数骤降保护沿用 `gen_machine_data.py` 的口径。

## 5. 生成流程与验证

```bash
cd /home/user/fgo-wiki
FGO_WIKI=/home/user/fgo-wiki python3 scripts/gen_trait_stats.py
```

- 生成 `entities/traits/特性：*.md`、`entities/traits/index.md`、`data/traits.json`。
- 脚本必须自检：
  1. `index.md` 条目数、每个 MD 头部计数、成员列表条数、`data/traits.json` 四项一致；
  2. 不出现 `collectionNo <= 0` 的从者；同名不合并；
  3. JP 标记、部分形态备注与 raw 一致；
  4. 样本：`龙` 49 人、`神性` 146 人、`持有灵衣之人` 113 人（以当前生成结果为准，若 raw 更新则重新核对）；
  5. `python3 scripts/gen_machine_data.py --check` 通过。
