# 从者素材需求契约：`data/servant_materials.json`

> 用途：给 FGOUID 的公共查询 `fgo从者素材` / `fgo<从者>素材` 与个人规划
> `fgo从者素材规划` / `fgo<从者>素材规划` 提供从者灵基再临、技能强化、追加技能强化
> 的本地素材需求。运行期 FGOUID 只读同步后的 `fgo.db`，不联网查素材需求。
> 本文是 `scripts/gen_servant_materials.py` 的规格；2026-12-25 初版，`schema_version=1`。

## 1. 数据范围与来源

- 来源：`raw/servants/CN/*.json` 与 `raw/servants/JP/*.json`。只收录
  `collectionNo > 0` 的从者（可玩从者；无图鉴编号的 NPC/敌方不收录）。
- 每个从者的三个素材字段均来自 raw 的对应字段：
  - `ascensionMaterials`：灵基再临，阶段 `0`–`3`（`0→1`、`1→2`、`2→3`、`3→4`）；
  - `skillMaterials`：技能强化，阶段 `1`–`9`（`1→2` … `9→10`），**单个技能**；
  - `appendSkillMaterials`：追加技能强化，阶段 `1`–`9`（`1→2` … `9→10`），
    **单个追加技能**。
- 每个阶段原样取 raw 的 `qp`（整数 QP）与 `items[]` 中的 `item.id`、`amount`；
  不改写、不乘倍、不合并阶段。`items[]` 同一阶段内保持 raw 顺序。
- 字段选用：**逐字段 CN 优先**。某字段在 CN raw 中存在且阶段非空时使用 CN；
  否则使用 JP raw 的同名字段。因此同一从者三个字段的来源可能不同，每个字段都
  记录实际来源 `region`（`CN` / `JP` / 空字符串）。
- 追加技能数：取 raw `appendPassive` 条数；技能组内技能数：取 raw `skills` 的
  不同 `num` 个数（CN raw 存在用 CN，否则 JP）。两者仅作展示/汇总参考，不改变
  “单技能素材表”的口径。
- 不包含：从者硬币、羁绊、灵衣、宝具、职阶技能、活动道具、未来预判、国服/日服
  差异推断；这些不由本契约生成。

**统计口径（下游必须一致）**

- `灵基再临`小表：4 个阶段。
- `技能强化`小表：**单个技能**的 9 个阶段，不乘技能数。
- `再临与技能总计`：灵基再临合计 + `skill_count` × 单个技能合计；不并入追加技能。
  当前可玩从者 `skill_count` 通常为 3。
- `追加技能强化`小表：**单个追加技能**的 9 个阶段，不乘 `append_skill_count`。
- 每张表的总计 QP = 各阶段 QP 相加；材料按 `id` 合并数量。最终展示排序由 FGOUID
  按 `item_names.priority` / 分类决定，不在本契约写死。

## 2. 原始字段示例

```json
{
  "ascensionMaterials": {
    "0": {"qp": 100000, "items": [{"item": {"id": 7001, "name": "セイバーピース"}, "amount": 5}]},
    "1": {"qp": 300000, "items": [{"item": {"id": 7001, "name": "セイバーピース"}, "amount": 12}]}
  },
  "skillMaterials": {
    "1": {"qp": 200000, "items": [{"item": {"id": 6001, "name": "剣の輝石"}, "amount": 5}]}
  },
  "appendSkillMaterials": {
    "1": {"qp": 200000, "items": [{"item": {"id": 6001, "name": "剣の輝石"}, "amount": 5}]}
  },
  "skills": [{"num": 1}, {"num": 2}, {"num": 3}],
  "appendPassive": [{}, {}, {}, {}, {}]
}
```

## 3. 输出契约（`schema_version=1`）

```json
{
  "schema_version": 1,
  "generated_at": "2026-12-25T20:00:00+08:00",
  "source": ["raw/servants/CN", "raw/servants/JP"],
  "desc": "从者灵基再临/技能强化/追加技能强化素材需求",
  "count": 489,
  "counts": {
    "servants": 489,
    "with_ascension": 476,
    "with_skill": 477,
    "with_append_skill": 477,
    "cn_fields": 1431,
    "jp_fields": 0
  },
  "items": {
    "106500": {
      "servant_id": 106500,
      "skill_count": 3,
      "append_skill_count": 5,
      "ascension": {
        "region": "JP",
        "stages": [
          {"stage": 0, "qp": 100000, "items": [{"id": 7001, "amount": 5, "name": "セイバーピース"}]}
        ]
      },
      "skill": {
        "region": "JP",
        "stages": [
          {"stage": 1, "qp": 200000, "items": [{"id": 6001, "amount": 5, "name": "剣の輝石"}]}
        ]
      },
      "append_skill": {
        "region": "JP",
        "stages": [
          {"stage": 1, "qp": 200000, "items": [{"id": 6001, "amount": 5, "name": "剣の輝石"}]}
        ]
      }
    }
  }
}
```

- 顶层 `count` 与 `counts.servants` 为 `items` 条目数；`counts.with_*` 为对应字段
  至少有一个非空阶段的从者数；`cn_fields` / `jp_fields` 为三个素材字段的实际来源
  计数（空字段不计）。
- 每个从者条目必有 `servant_id`、`skill_count`、`append_skill_count`、
  `ascension`、`skill`、`append_skill`；三个字段各有 `region` 与 `stages`。
  无数据时 `region=""`、`stages=[]`。
- `stages[]` 按阶段升序；字段非空时阶段集合必须分别为 `0..3` / `1..9` / `1..9`。
  raw 缺失任一阶段时生成器报错并保留旧文件，不补造、不静默写出不完整契约。
- 每个阶段 `items[]` 项的 `id` / `amount` 为正整数，`name` 为所选 raw 道具名
  （CN raw 为中文名、JP raw 为日文名；缺失为空字符串）；同一阶段不应出现重复 `id`。
  `name` 仅作展示/核对回退，FGOUID 主显示名仍以 `item_names` 的 CN 优先名称为准。
- `counts` 每次生成按实际数据重算；文件写入前原子替换。`artifacts_meta.json` 记录
  `servant_materials.json` 的 `count`、`counts`、`generated_at`、`sha256`。
- 条数骤降保护：新 `counts.servants` 比上次少 10% 以上时保留旧文件并返回非零，
  确认后可用 `--force` 覆盖。

## 4. 生成与缓存

- 生成脚本：`scripts/gen_servant_materials.py`，只读 `raw/servants/`，不联网。
- `--check`：只校验已生成文件（不写文件），校验失败返回非零。
- `--force`：跳过条数骤降保护（raw 确实大批减少时使用）。
- 登记到 `scripts/sync_all.py` 的 `STEPS`（位于 `cards_all` 之后、`traits` 之前）；
  每日同步会按 raw 重生成契约。
- raw `servants` 不入库；本契约与 `data/servant_cards.json` 一样是生成产物，禁止手改。

## 5. 验收

- `data/servant_materials.json` 存在、`schema_version=1`，`items` 覆盖所有
  `collectionNo > 0` 的 raw 从者。
- 示例 `106500`（ロード・ログレス）：`ascension` 4 阶段 QP 合计 440 万；
  `skill` 单技能 QP 合计 5440 万；`skill_count=3`（合计 1.632 亿）；追加技能
  `append_skill_count=5`，小表单技能 QP 合计 5440 万；每阶段材料与 raw 一致。
- 示例 `100100`（阿尔托莉雅·潘德拉贡）：CN 字段优先；三字段的 `region`、阶段、
  QP、items 与 CN raw 一致；若 CN 缺失字段则回退 JP 并标 `region="JP"`。
- 无素材数据的从者（如部分 NPC/玛修 raw 空）：三个字段 `stages=[]`、`region=""`，
  仍保留从者条目，供下游显示「暂无素材需求数据」。
- 用 `test_servant_materials.py` 覆盖：逐字段 CN 优先/JP 回退、阶段排序、QP/items
  原样、空字段、`skill_count`/`append_skill_count`、合法性校验、`--check`。
