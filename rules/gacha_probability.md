# 抽卡概率规则（`data/gacha_probability.json`）

`data/gacha_probability.json` 是**全局版本级规则契约**，只描述“当前版本怎么抽、怎么算概率/保底”，不按卡池 ID 存数值。
人类可读规则页：`entities/mechanics/gacha_probability.md`。
卡池本身（名称、时间、`featured`、`available`）继续由 `data/gacha_ids.json` 承担，见 `rules/gacha.md`；两边不得互相复制字段。

## 归属与维护方式

- 本文件是**人工维护的公开规则数据**，不由 Atlas/Mooncell 自动生成，也不随每日同步重写。
- 数据来自官方公告/游戏内公示，Mooncell 等社区 wiki 仅作交叉核对；每条规则必须在 `sources` 中带可访问的来源链接和核对日期。
- 官方公告没有给出或无法确认的数值不硬写：写入 `unverified`，对应值用 `null` 或省略，并在规则页标注“未公开/待核”。
- 概率变化时更新当前值、`verified_at`、`sources`；如需计算历史卡池，再追加按生效日期排列的规则版本，不为每个卡池复制概率。

## 字段

顶层：

| 字段 | 说明 |
|---|---|
| `schema_version` | 当前为 `2`；结构变更时递增（`2` 增加 `pity.history` 历史阶段） |
| `kind` | 固定为 `gacha_probability` |
| `region` | 当前口径：`CN` |
| `verified_at` | 人工核对日期 |
| `sources` | 来源数组：`id` / `type` / `title` / `url` / `retrieved_at` |
| `base_rates` | 每张卡的基础概率：从者/礼装 × ★5/★4/★3 |
| `pickup_rates` | 单 UP 与同稀有度多 UP 的每张概率；`count_semantics` 说明 key 含义 |
| `summon` | 单抽/十连成本、抽数、4★以上/3★以上保底 |
| `pity` | 330 抽确定召唤：当前规则、阈值、等价十连成本、计数/重置/继承规则；`history` 为按时间排列的三阶段历史 |
| `special.lucky_bag` | 福袋必得规则与费用；每骑概率未公开 |
| `special.friend_point` | 友情点费用、每日免费次数、限时 4★ 3 倍；基础概率未公开 |
| `unverified` | 尚未找到官方明确依据的项目列表 |

口径：

- 概率一律用 `0`~`1` 的小数表示（`0.008` = 0.8%），不用百分号字符串。
- `pickup_rates` 中 `servant["4"]["2"] = 0.012` 表示“同时 2 张 ★4 从者 UP 时，每张单抽概率 1.2%”，不是合计。
- 330 保底以 `threshold_summons = 330` 为主；`equivalent_cost_quartz_at_ten_pull = 900` 只是按 30 石 = 11 抽折算的十连成本，全单抽阈值仍是 330 抽（990 石）。
- `pity` 仅适用于限时推荐召唤；卡池页面、日替档期分别计数且不继承；用户当前累计次数是运行期状态，**不进 wiki**。
- `pity.history` 是国服三阶段历史，按 `effective_from` / `effective_to`（北京时间 ISO 8601）排列：
  - `mode=none`：无确定召唤（2024-07-18 维护前）；
  - `mode=once_per_pool`：单个限时推荐召唤卡池仅保底 1 次（2024-07-18 维护后起）；
  - `mode=repeat_every_330`：单池每 330 抽保底 1 个，触发或提前出目标后重置并可再次触发（2025-07-28 维护后起，当前仍是此阶段）。
- `history[].first_gacha_id` 记录该阶段**首个生效卡池**；`gacha_names.started_at` 可能记录维护开始时刻，阶段判定应优先用 `first_gacha_id`，其余卡池再用官方 `effective_*` 边界，不能直接拿维护开始时间当开服时间。
- 10 周年（2026-07-29）没有再次切换阶段，仍沿用 `repeat_every_330`。
- `gacha_ids.json` 不写 `rates` / `probability` 等字段；需要逐池展示时用 `featured` 对应本规则计算或读取游戏内召唤详情。

## 当前数值来源

- 基础六档概率：官方国服[概率公示](https://game.bilibili.com/fgo/news.html#!news/0/1/1509)。
- 11 连、4★/3★ 保底、330 确定召唤当前规则：官方国服[2027 新年推荐召唤公告](https://game.bilibili.com/fgo/news.html#!news/0/1/18778)。
- 330 确定召唤三阶段历史：国服[8周年开幕前夕推荐召唤](https://game.bilibili.com/fgo/news.html#!news/0/1/14021)、[2024-07-18 维护公告](https://game.bilibili.com/fgo/news.html#!news/0/1/14019)、[2025-07-27 维护公告](https://game.bilibili.com/fgo/news.html#!news/0/1/15997)、[9周年活动公告](https://game.bilibili.com/fgo/news.html#!news/0/1/15998)、[9周年太空埃列什基伽勒推荐召唤](https://game.bilibili.com/fgo/news.html#!news/0/1/15999)、[10周年 U-奥尔加玛丽推荐召唤](https://game.bilibili.com/fgo/news.html#!news/0/1/18182)。
- ★4 从者单 UP 2.1%、双/三 UP 各 1.2%/0.8%：官方日服[2023 年新年活动公告](https://news.fate-go.jp/2023/newyear2023_cp/)。
- 单 UP 礼装 2.8%/4%/8%、★5 单 UP 0.8%、★3 单 UP 4% 与国服 ★4 2.1%：Mooncell 卡池页（7 周年、2024 国服怖军、1200 万 DL 等）；★5 双 UP 各 0.4% 用 GameWith 交叉核对。
- 福袋：官方国服[2027 年新年福袋公告](https://game.bilibili.com/fgo/news.html#!news/0/1/18779)。
- 友情点费用/免费次数：Mooncell 友情点召唤页；限时 ★4 3 倍：官方国服[哈贝特洛特友情点推荐召唤公告](https://game.bilibili.com/fgo/news.html#!news/0/1/18606)。

## 验证

- `scripts/test_gacha_probability.py`：基础概率合计、UP ≤ 基础档位、十连 10+1=11、330/900 关系、保底计数规则、三阶段历史（mode/max_guarantees/首个 gachaId/生效边界）、来源引用完整性、`gacha_ids.json` 不重复保存概率。
- 同步更新 `entities/mechanics/gacha_probability.md` 中的人读表格；改数值时两者必须同提交。

## 下游

当前任务只落公共 wiki 数据；FGOUID 后续如需要全局概率/保底展示或计算，应通过自己的同步/读取逻辑消费本契约，不在插件内另写一份常量。
