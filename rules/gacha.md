# 卡池契约（`data/gacha_ids.json`）

`data/gacha_ids.json` 给下游 FGOUID 提供卡池名称、类型、时间和从者名单。

> 抽卡基础概率、UP 概率、11 连保底与 330 抽确定召唤属于**全局规则**，维护在 `rules/gacha_probability.md` / `data/gacha_probability.json`；本文件不按卡池存概率。
生成脚本：`scripts/gen_machine_data.py::gen_gacha_ids`。
输入：`raw/atlas/nice_gacha.json`（Atlas CN 导出）+ `overrides/gacha_extra.json`（Chaldea 维护的 2016～2019 缺失游戏池 ID/名称/时间）+ `raw/gacha/gacha_raw.json`（补 2016 年起旧池缺失的 UP 名单）+ `overrides/gacha_available.json` + `overrides/gacha_featured.json` + `overrides/gacha_daily_schedules.json`（每日替换池批量日替时序）+ `overrides/gacha_dates.json`（人工核对后的异常开闭池时间覆盖）。

## 字段

`items[gachaId]`：

| 字段 | 说明 |
|---|---|
| `name` | 国服卡池名（Atlas 原文） |
| `type` | 货币/付费类型：`stone` / `chargeStone` / `friendPoint`；**不是**内容分类 |
| `opened_at` / `closed_at` | 开池/关池时间（Unix 秒） |
| `featured` | **UP 从者**名单（概率提升对象）。每日替换池优先取 `overrides/gacha_daily_schedules.json` 的逐 gachaId 时序；非每日替换池若命中 `overrides/gacha_featured.json` 的人工名单则用人工名单；否则 Atlas `featuredSvtIds` 优先；2016 年起旧池 Atlas 为空时，按开池日落在 Mooncell 池区间，并用归一化卡池名 / 池名含 Mooncell 池内从者名 / 共同事件关键词匹配，从 Mooncell `servant_ids`（图鉴编号→内部 ID）补录；男性/女性/普通池不混配；有歧义/匹配不到保持空，不覆盖 Atlas 已有值 |
| `available` | 可选。官方公告「召唤对象从者」明确列出的**池内可获得从者**（含 4★/3★）；仅特殊池补录。不是 UP 名单，不改变 `featured`。未补录的条目不写该字段（消费端默认空） |

`available` 的口径：

- 只收官方公告【召唤对象从者】一栏**逐一列名**的从者，按内部从者 ID 存完整名单（含 4★/3★）；
- 公告用「所有★3（R）从者」等概括、未逐一列名的通用低星不展开；
- 官方明确排除的从者不写入（如英灵极点排除 4★ BB/玛修）；
- 特殊池的 `featured` 保持 Atlas 的 `[]`（官方说明从者不是推荐召唤对象），`available` 与 `featured` 分开表达；
- 同一期按日程替换的卡池若官方说明「从者召唤对象共通」，各 `gachaId` 写同一份名单。

## 维护方式

- 2026 年特殊池先补在 `overrides/gacha_available.json`：`{gachaId: [从者ID, ...]}`；
- 单池 UP 名单经人工核对后补在 `overrides/gacha_featured.json`：`{gachaId: [从者ID, ...]}`；用于**非每日替换池**的特殊/缺失名单。每日替换池的逐日名单走上面的批量文件，不要逐池追加人工 override；
- 名单来自国服官方公告（B 站公告正文）与 Mooncell 卡池页 `推荐召唤从者` 的交叉核对；
- 新增特殊池/复刻时只改 upstream `overrides/gacha_available.json`，再跑
  `python3 scripts/gen_machine_data.py` 生成 `data/gacha_ids.json`；
- 下游 FGOUID 的 `gacha_names.available` 由 `tools/sync_gacha_ids.py` 同步，不手改数据库。
- `overrides/gacha_dates.json` 只覆盖已核对的 `opened_at`/`closed_at`（如 2026-07-29 的 `冠位戴冠战：Extra` 推荐召唤 5003428～5003486：Atlas 误记为 08-26；同一批 ID 后在 08-26 再次出现抽取，当前按最早开放/最晚关闭合并窗口）；新增日期修正必须写清公告/用户抽取证据。
- 2016～2019 早期国服池：Atlas CN 导出缺少部分 gachaId；`overrides/gacha_extra.json` 收 Chaldea `mstGachaCNExtra.json` 的 117 条 id/名称/时间（只增不改 Atlas），`featured` 仍按上面规则由 Mooncell 兜底；匹配不到保持空。
- 公开来源调查结论（2026-12-31，2027-01-02 补）：Atlas CN/JP `mstGacha`、Chaldea `mstGachaCNExtra` 没有更早的完整 UP 结构化数据；每日替换池的逐日名单已由 Mooncell 日替表批量补齐（见上），不受此限制。账号抽卡记录里仍出现的早期 5 位旧 gachaId（多为剧情/日常池）在可获得的公开数据中查不到名称/UP，暂不强行补录。


## 每日替换池逐日 UP（批量）

`overrides/gacha_daily_schedules.json` 是**批量生成、勿手改**的逐日卡池表，覆盖国服所有名称含「每日替换」的 gachaId：

- `items[gachaId].featured`：该 gachaId 自身时间窗内的 UP 从者（图鉴编号转内部 ID，含 5★/4★/3★，与卡池契约口径一致）；
- `items[gachaId].source`：`scheduled`（日替表逐行匹配）、`class`（职阶区别池按当日职阶展开）、`ce_only`（概念礼装池，UP 从者空）、`fixed`（页面无日替表，保留固定名单）；
- `items[gachaId].group`：所属 Mooncell/Atlas 活动组，仅用于审计。

数据来源是 Mooncell 年度已结束卡池页 → 活动详情页「卡池日替情况」的日期/时段与从者表。逐 gachaId 的 `opened_at`/`closed_at` 仍由 `data/gacha_ids.json` 提供；`featured` 只表示该 gachaId 窗口内的名单。

规则：

- 每日替换池不得再用整期活动级 `servant_ids` 并集填充所有日替 gachaId；旧逻辑仅可用于**非每日替换**旧池；
- 职阶区别推荐召唤按当天职阶从该组全量名单中展开，不能用所有职阶的并集；
- 概念礼装池、英灵纪行等没有 UP 从者的日替池写空数组；
- 页面无日替表的活动（如部分复刻/固定推荐召唤）保留 Mooncell/Atlas 的固定名单，来源标记为 `fixed`；
- 新增/复刻每日替换池后，必须补全该批量文件；`scripts/test_gacha_ids.py` 会校验所有每日替换 gachaId 都有条目且与 `data/gacha_ids.json` 一致。不要通过逐个追加 `overrides/gacha_featured.json` 来补日替池。

当前快照：898 个每日替换 gachaId（`scheduled` 797、`fixed` 44、`ce_only` 33、`class` 24），核对日期 2027-01-02。合并前/数据更新后运行 `python3 scripts/audit_gacha_daily_schedules.py`。
