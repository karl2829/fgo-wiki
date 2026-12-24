# 素材掉落契约：`data/material_drops.json`

> 用途：给 FGOUID `fgo素材 <素材名>` 提供「可刷取素材 → 常驻高效率副本」查询的本地数据。
> 运行期 FGOUID 只读同步后的 `fgo.db`，不联网查掉落。本文是 `scripts/gen_material_drops.py` 的规格。
> 2026-12-19 扩展：新增白纸化自由本 / 常驻戴冠战、副本敌人简略配置、`farmable` 可刷取标记；后追加「日服最近一年（含当前/未来）限时活动本」`event` 类别（FGOUID `活动`/`全部` 筛选，作为国服未来一年排期参考）；`schema_version` 仍为 1（向后兼容的字段扩展）。

## 1. 数据范围

- **掉落地域：日服（JP）**。Atlas 的 CN quest phase 当前 `drops=[]`（没有 Rayshift 掉落样本），不能用 CN 接口做掉率排序；CN 有道具名/关卡名时由消费端优先展示中文名。
- **副本范围：三类常驻可重复刷取副本 + 日服最近一年（含当前/未来）限时活动本**，每条 `quests[]` 用 `category` 区分：
  1. `free`：`basic/JP/quest/phase/search?type=free` 的普通常驻自由本；每个 quest 取 `phases` 最大值（最新 phase，与关卡配置卡默认一致）。
  2. `white_paper`：白纸化地球自由本，取 `nice/JP/war/401` 的 spots 中 `type=free` 的 quest；只收录 `afterClear="repeatLast"`、`closedAt` 为永久哨兵（`>= 1890000000`，约 2029-12-31）、且不带 `notRetrievable`/`forceToNoDrop` 的常驻可重复本。
     - 不收录 `afterClear="close"` 的高难度一次性本、奥尔加玛丽关卡/限定重演等；它们不是可重复刷素材的副本。
  3. `crown`：常驻冠位戴冠战（`冠位研鑽戦`）。从 Atlas `basic_war` 中找出 `冠位戴冠戦` 各职阶 war，在 `nice/JP/war/{war_id}` 的 quests 中只收录 `type="event"`、名称含 `冠位研鑽戦`、`afterClear="repeatLast"`、`closedAt` 为永久哨兵的常驻版本。
     - 不收录 `冠位解放戦`/`冠位認定戦`（`afterClear="close"`，一次性）和限时批次（`closedAt` 已过/非永久哨兵）；不收录 `冠位名代戦` 等其他系统。
  4. `event`：**日服最近一年（含当前/未来）**的限时活动本，作为国服未来一年的排期参考。从 Atlas `basic_event`（`export/JP/basic_event.json`）筛选 `type="eventQuest"`、`warIds` 非空、`endedAt` 早于永久哨兵且 **`endedAt >= now - 365×86400`**（最近 365 天内结束，或尚未结束/尚未开始）的活动；再拉取对应 `nice/JP/war/{war_id}`，只收录 `type="event"`、`afterClear="repeatLast"`、`consumeType` 为 `ap`/`apAndItem`、非 `notRetrievable`/`forceToNoDrop` 的 quest。
     - 不按 quest `closedAt > now` 过滤：事件本身在 365 天窗口内即收录其可重复 AP 任务，即使该 quest 已经随活动结束关闭（例如 2026-06-12～06-26 的「夏予習版:雀のお宿の活動日誌～閻魔亭繁盛記～」war 9201 在 2026-12 生成时仍应收录）。
     - `now` 取生成时刻（每日同步自然滚动：活动结束超过 365 天后下次同步移除；Atlas 出现未来活动数据时自动进入）；永久开放的主线/幕间/冠位名代战等 `endedAt` 为 2029 哨兵的活动不归入 `event`。
     - 每个活动 quest 额外带 `event_name_jp`（Atlas `basic_event.name`，JP 原文）、`event_start_at`/`event_end_at`（Unix 时间戳，来自 `basic_event.startedAt/endedAt`）；非活动 quest 为空字符串/0。消费端据此显示活动名与 JP 日期。
     - **不收录超过 365 天的历史活动**；活动本掉落仅作日服近一年/国服未来一年排期参考，不冒充国服当前活动。
- 只取 `NiceQuestPhase.drops[]` 中 `type="item"`、`dropExpected > 0`、`runs > 0` 的行；保留物品 ID、数量档位 `num`、样本次数、期望掉落次数/方差。
- `consume_type` 允许 `ap`（普通自由本）与 `apAndItem`（白纸化地球/常驻戴冠战：AP + 风暴罐×1）；额外消耗保存在 `consume_items`（`[{item_id, amount}]`），普通 free quest 为空数组。
- **地图地点 `spot_cn`**：生成时读取 CN `raw/atlas/nice_war.json`（`fetch_atlas_exports.py` 产出的 Atlas CN war spots）建立 quest → 中文 spot 映射；白纸化地球的 `大洋洲南部区域` 等地图坐标即来自该字段。普通 free / 白纸化按 spot 下的 quest 直接映射；冠位戴冠战 war 的 quest 在 CN war 的 spot 列表里挂空 spot，但该 war 只有一个非空 spot（`迦勒底之门`），映射时用这个唯一非空 spot；CN 尚未收录的 quest 置空字符串，消费端回退 `spot_jp`。
- 不计算 `AP/个`、Top N 与样本门槛筛选；这些由消费端按展示口径计算（默认 `runs >= 100`）。

## 2. 素材名翻译与可刷取标记

- 道具来源：Atlas `export/CN/nice_item.json` 与 `export/JP/nice_item.json`。
- 物品 ID 以 **CN、JP 合集**为准：
  - CN 存在该 ID：`name` 使用 CN 的 `name`，`name_region="CN"`。
  - CN 不存在该 ID：`name` 回退 JP 的 `name`，`name_region="JP"`。
- 同时保留 `name_jp`、`type` 和 Atlas `icon`，供 FGOUID 展示与检索；CN 已有素材必须展示 CN 名，不能把 JP 名当国服名。
- 物品表包含全部道具，以便命令区分「未找到素材」和「不可刷取素材」。
- **`farmable`**：生成结束、全部 `quests` 确定后统一计算：
  - 某个道具只要出现在任一收录副本（常驻三类或近一年活动本）的 `drops` 中，则 `farmable=true`；否则 `false`。只被近一年活动本掉落的素材也可查询；FGOUID 默认常驻无数据时会提示改用 `活动`/`全部`。
  - 圣晶石、圣杯、传承结晶等不出现在可重复副本掉落的道具为 `false`，FGOUID 不提供刷取查询；`星冠结晶`、`遗灵盒` 等虽为特殊素材但可由常驻戴冠战/白纸化副本刷取，则为 `true`。
  - `farmable` 不是人工白名单；若未来副本新增掉落，生成器自动随 `drops` 更新。

## 3. 输出契约（`schema_version=1`）

```json
{
  "schema_version": 1,
  "generated_at": "2026-12-19T14:00:00+08:00",
  "source": {
    "drops": "https://api.atlasacademy.io/nice/JP/quest/{quest_id}/{phase}",
    "names": "https://api.atlasacademy.io/export/{CN,JP}/nice_item.json",
    "drop_region": "JP",
    "name_region": "CN优先/JP兜底",
    "categories": "free / white_paper / crown / event（日服最近一年，含当前与未来）"
  },
  "counts": {
    "items": 2002, "quests": 420, "drops": 0,
    "categories": {"free": 324, "white_paper": 19, "crown": 77, "event": "示例：随近一年活动数波动"}
  },
  "items": {
    "6512": {
      "name": "龙之牙", "name_jp": "竜の牙", "name_region": "CN",
      "type": "skillLvUp", "icon": "https://static.atlasacademy.io/CN/Items/6512.png",
      "background": "bronze", "drop_priority": 8200, "priority": 202,
      "started_at": 0, "ended_at": 0, "farmable": true
    }
  },
  "quests": [
    {
      "quest_id": 93040101, "phase": 1, "category": "white_paper",
      "name_jp": "凍土の試練",
      "war_jp": "オーディール・コール", "spot_jp": "ロシアエリア",
      "spot_cn": "俄罗斯区域",
      "event_name_jp": "", "event_start_at": 0, "event_end_at": 0,
      "recommend_lv": "90++",
      "type": "free", "flags": ["displayLoopmark"],
      "consume": 40, "consume_type": "apAndItem",
      "consume_items": [{"item_id": 49, "amount": 1}], "runs": 7564,
      "enemies": [
        [{"name": "ラズルシャーチ", "hp": 108774}, {"name": "クリチャーチ", "hp": 127143}],
        [{"name": "殺戮猟兵", "hp": 146573}, {"name": "殺戮猟兵", "hp": 237564}, {"name": "殺戮猟兵", "hp": 537564}]
      ],
      "drops": [
        {"item_id": 6534, "num": 1, "runs": 7564, "drop_count": 3192,
         "drop_expected": 0.422, "drop_variance": 0.2}
      ]
    }
  ]
}
```

- 顶层 `counts.items` 是全部道具数；`counts.quests` 是写入 `quests` 的条目数；`counts.drops` 是条目内 `drops` 行数；`counts.categories` 按四类统计（`event` 数量随近一年活动数波动，可为 0；上面为示例）。
- `quests[].runs` 取该 phase 掉落样本的最大 `runs`（用于概览，不参与逐物品排序）。
- `quests[].enemies` 是**按 wave 分组的敌人简略配置**：外层按 `NiceQuestPhase.stages[]` 顺序，每个内层列表元素为 `{name, hp}`，`name` 来自 `stage.enemies[].svt.name`（JP 原文），`hp` 来自 `stage.enemies[].hp`；不保存等级/技能/特性。消费端从 JP 数据展示，卡面按 wave 输出「敌人 HP」。
- 「其他掉落素材」不单独生成字段：消费端用同一 `quests[].drops` 中除查询素材之外的材料行（`skillLvUp`/`tdLvUp`，排除 QP）实时得到。
- `quests[].spot_cn` 是 CN 地图地点（可能为空）；消费端显示位置时用 `spot_cn` 优先、空则回落 `spot_jp`，并与 CN `quest_names.war`（没有则 JP `war_jp`）拼成「章节 ｜ 地点」。
- `quests[].recommend_lv` 是日服副本的推荐等级原文（取 Atlas nice phase `recommendLv`，如 `90++`、`90★★`；缺失为空字符串），消费端在卡片/文字里展示「推荐等级」；不参与 `AP/个` 效率排序。
- `items[].background` / `items[].drop_priority` / `items[].priority` 取首选道具源（CN 存在用 CN，否则 JP）的 Atlas `background` / `dropPriority` / `priority`，供消费端按与 `fgo阵容配置` 相同的掉落展示顺序排序（特殊道具 → 金/银/铜材料 → 秘石/魔石/辉石 → 金/银棋子 → 狗粮 → 其他 → 量子；同类按 `dropPriority` 降序、`priority` 降序）；缺字段用空字符串/0。
- `items[].started_at` / `items[].ended_at` 取首选道具源（CN 存在用 CN，否则 JP）的 Atlas `startedAt` / `endedAt`（Unix 秒；缺字段为 0）。供消费端判断限时道具是否已到期（`0 < ended_at < now`；`0` 或 2038 永久哨兵 `2145888000` 视为无到期），**向后兼容的字段扩展，`schema_version` 仍为 1**。
- 字段名固定；变更字段需同步修改 fgo-wiki 生成器、FGOUID `tools/sync_material_drops.py` 和模块文档。
- `event` quest 的 `name_jp/war_jp/spot_jp` 是日服原文，`spot_cn` 仅在 CN `nice_war` 已有该活动/地点时非空；消费端回退 JP 原文并标注「日服近一年活动参考」；`event_name_jp` 为活动名（basic_event.name），`event_start_at/event_end_at` 为活动起止 Unix 时间戳，消费端按 JP 时间显示日期。
- 生成脚本抓取网络失败、schema 不合法、条数异常时**不覆盖旧文件**并返回非零；保留旧契约等下次同步。

## 4. 抓取与缓存

- 原料缓存放 `raw/atlas/`（gitignore；其中 `nice_war.json` 为 `fetch_atlas_exports.py` 产出的 CN war 导出，生成器读取它建立 `spot_cn`）：
  - `material_drops_items_CN.json` / `material_drops_items_JP.json`
  - `material_drops_free_phases_JP.json`（普通 free quest 列表）
  - `material_drops_basic_war_JP.json`（发现戴冠战 war）
  - `material_drops_war401_JP.json`（白纸化地球 spots/quests）
  - `material_drops_war_JP_<war_id>.json`（各冠位戴冠战/近一年活动 war）
  - `material_drops_basic_event_JP.json`（发现最近一年含当前/未来的日服限时活动）
  - `material_drops_phase_JP/<quest_id>_<phase>.json`（所有收录 quest 的 nice phase）
- 缓存 20 小时；`--force` 强制重抓。网络请求带 UA、失败重试；任一必需请求最终失败则中止生成；活动 war 尚未可查（404）时跳过该活动，不阻断生成。
- 生成步骤登记在 `scripts/sync_all.py` 的 `STEPS` 中（`material_drops`，位于道具同步之后）；在 `SOFT_STEPS` 中，网络失败不阻断其它同步且保留旧契约。
- 生成后更新 `data/artifacts_meta.json` 的 `material_drops.json` 条目（count/counts/generated_at/sha256）；写出临时文件后原子替换；禁止手改 `data/material_drops.json`。条数骤降保护只比较常驻三类（free/white_paper/crown）的副本数和掉落行数，活动滚动导致的 `event` 增减不触发保护。

## 5. 验收

- `data/material_drops.json` 存在且 `schema_version=1`；`counts.categories` 有 `free`/`white_paper`/`crown`/`event` 四类，前三类 >0，`event` 最近一年/未来活动时 >0（可为 0）；每个 quest 有字符串 `recommend_lv`（可为空）；每个 item 有字符串 `background`、非负整数 `drop_priority`/`priority`/`started_at`/`ended_at`。
- `items` 中 CN 已收录素材名必须是 CN 名（例如 6512 应为「龙之牙」而不是「竜の牙」）；`items["6512"].farmable == true`，`items["6999"].farmable == false`（传承结晶）、`items["7999"].farmable == false`（圣杯）、`items["2"].farmable == false`（圣晶石）。
- `quests` 中 `category ∈ {free, white_paper, crown, event}`；每个 `quest_id` 唯一（同一 quest 只收一个最新/常驻 phase）；每个 quest 都有 `enemies` 列表（允许某 wave 为空但结构存在）；`spot_cn` 为字符串（CN 未收录可为空）。白纸化示例 `94100501`（蛇龙的恶作剧）的 `spot_cn` 应为「大洋洲南部区域」；近一年活动示例（若在生成时刻 365 天窗口内）：2026-06-12～06-26 war 9201 的 `94157610`（お手伝い 道案内）应为 `category="event"`、`event_name_jp` 为 `夏予習版:雀のお宿の活動日誌～閻魔亭繁盛記～`，`event_start_at`/`event_end_at` 为对应时间戳。
- 白纸化示例：`93040101`（凍土の試練）应存在且 `category="white_paper"`；常驻戴冠战示例：`94145431`（冠位研鑽戦〔セイバー〕Ⅰ）应存在且 `category="crown"`；两者都不应包含一次性/限时版本。
- `drop_expected` 约等于 `drop_count / runs`；`num >= 1`；`consume_type ∈ {ap, apAndItem}`；`apAndItem` 的 `consume_items` 非空（当前为风暴罐 item_id=49 ×1）。
- FGOUID 同步后 `item_names`、`material_drop_quests` 行数与契约一致；`fgo素材 龙之牙` 可出图；`fgo素材 圣晶石` 返回不可刷取提示。
