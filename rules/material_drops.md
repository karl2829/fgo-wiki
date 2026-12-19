# 素材掉落契约：`data/material_drops.json`

> 用途：给 FGOUID `fgo素材 <素材名>` 提供「素材 → 常驻自由本高效率副本」查询的本地数据。
> 运行期 FGOUID 只读同步后的 `fgo.db`，不联网查掉落。本文是 `scripts/gen_material_drops.py` 的规格。

## 1. 数据范围

- **掉落地域：日服（JP）**。Atlas 的 CN quest phase 当前 `drops=[]`（没有 Rayshift 掉落样本），不能用 CN 接口做掉率排序。
- **副本范围：`type=free` 的常驻自由本**；首版不收录 main / event / 修炼场。
- 每个 quest 只取 **最新 phase**（`phases` 最大值；与 `quest_config_card.load_model` 的默认一致），避免同一副本多个 phase 重复占榜。
- 只取 `NiceQuestPhase.drops[]` 中 `type="item"`、`dropExpected > 0`、`runs > 0` 的行；保留物品 ID、数量档位 `num`、样本次数、期望掉落次数/方差。
- 不计算 `AP/个` 排序，也不做样本门槛筛选；这些由消费端按展示口径计算（默认 `runs >= 100`）。

## 2. 素材名翻译规则

- 道具来源：Atlas `export/CN/nice_item.json` 与 `export/JP/nice_item.json`。
- 物品 ID 以 **CN、JP 合集**为准：
  - CN 存在该 ID：`name` 使用 CN 的 `name`，`name_region="CN"`。
  - CN 不存在该 ID：`name` 回退 JP 的 `name`，`name_region="JP"`。
- 同时保留 `name_jp`、`type` 和 Atlas `icon`，供 FGOUID 展示与检索；CN 已有素材必须展示 CN 名，不能把 JP 名当国服名。
- 物品表包含全部道具（含暂未进入自由本掉落的道具），以便 `fgo素材` 能识别素材名并返回「暂无掉落数据」，而不是误报「未找到素材」。

## 3. 输出契约（`schema_version=1`）

```json
{
  "schema_version": 1,
  "generated_at": "2026-12-19T13:00:00+08:00",
  "source": {
    "drops": "https://api.atlasacademy.io/nice/JP/quest/{quest_id}/{phase}",
    "names": "https://api.atlasacademy.io/export/{CN,JP}/nice_item.json",
    "drop_region": "JP",
    "name_region": "CN优先/JP兜底"
  },
  "counts": {"items": 2001, "quests": 0, "drops": 0},
  "items": {
    "6512": {
      "name": "龙之牙",
      "name_jp": "竜の牙",
      "name_region": "CN",
      "type": "skillLvUp",
      "icon": "https://static.atlasacademy.io/CN/Items/6512.png"
    }
  },
  "quests": [
    {
      "quest_id": 93000001,
      "phase": 3,
      "name_jp": "屋敷跡",
      "war_jp": "特異点F\n燃え盛る汚染都市 冬木",
      "spot_jp": "屋敷跡",
      "type": "free",
      "flags": ["displayLoopmark"],
      "consume": 3,
      "consume_type": "ap",
      "runs": 223958,
      "drops": [
        {
          "item_id": 6516,
          "num": 1,
          "runs": 223958,
          "drop_count": 19659,
          "drop_expected": 0.0878,
          "drop_variance": 0.08
        }
      ]
    }
  ]
}
```

- 顶层 `counts.items` 是全部道具数；`counts.quests` 是写入 `quests` 的条目数；`counts.drops` 是条目内 `drops` 行数。
- `quests[].runs` 取该 phase 掉落样本的最大 `runs`（用于概览，不参与逐物品排序）。
- 字段名固定；变更字段需同步修改 fgo-wiki 生成器、FGOUID `tools/sync_material_drops.py` 和模块文档。
- 生成脚本抓取网络失败、schema 不合法、条数异常时**不覆盖旧文件**并返回非零；保留旧契约等下次同步。

## 4. 抓取与缓存

- 原料缓存放 `raw/atlas/`（gitignore）：
  - `material_drops_items_CN.json` / `material_drops_items_JP.json`
  - `material_drops_free_phases_JP.json`
  - `material_drops_phase_JP/<quest_id>_<phase>.json`
- 缓存 20 小时；`--force` 强制重抓。网络请求带 UA、失败重试；任一必需请求最终失败则中止生成。
- 生成步骤登记在 `scripts/sync_all.py` 的 `STEPS` 中，位于道具同步之后；生成后更新 `data/artifacts_meta.json` 的 `material_drops.json` 条目（count/counts/generated_at/sha256）。
- 生成器写出临时文件后原子替换；禁止手改 `data/material_drops.json`。

## 5. 验收

- `data/material_drops.json` 存在且 `schema_version=1`；`items` 中 CN 已收录素材名必须是 CN 名（例如 6512 应为「龙之牙」而不是「竜の牙」）。
- `quests` 全部 `type=free`，每个 `quest_id` 唯一，`phase` 为该 quest 最新 phase。
- `drop_expected` 约等于 `drop_count / runs`；`num >= 1`；`consume_type=ap`。
- FGOUID 同步后 `item_names` 与 `material_drop_quests` 行数与契约一致；`fgo素材 龙之牙` 可出图。
