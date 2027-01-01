# 卡池契约（`data/gacha_ids.json`）

`data/gacha_ids.json` 给下游 FGOUID 提供卡池名称、类型、时间和从者名单。

> 抽卡基础概率、UP 概率、11 连保底与 330 抽确定召唤属于**全局规则**，维护在 `rules/gacha_probability.md` / `data/gacha_probability.json`；本文件不按卡池存概率。
生成脚本：`scripts/gen_machine_data.py::gen_gacha_ids`。
输入：`raw/atlas/nice_gacha.json`（Atlas CN 导出）+ `overrides/gacha_extra.json`（Chaldea 维护的 2016～2019 缺失游戏池 ID/名称/时间）+ `raw/gacha/gacha_raw.json`（补 2016 年起旧池缺失的 UP 名单）+ `overrides/gacha_available.json` + `overrides/gacha_featured.json`。

## 字段

`items[gachaId]`：

| 字段 | 说明 |
|---|---|
| `name` | 国服卡池名（Atlas 原文） |
| `type` | 货币/付费类型：`stone` / `chargeStone` / `friendPoint`；**不是**内容分类 |
| `opened_at` / `closed_at` | 开池/关池时间（Unix 秒） |
| `featured` | **UP 从者**名单（概率提升对象）。`overrides/gacha_featured.json` 的人工名单优先级最高；否则 Atlas `featuredSvtIds` 优先；2016 年起旧池 Atlas 为空时，按开池日落在 Mooncell 池区间，并用归一化卡池名 / 池名含 Mooncell 池内从者名 / 共同事件关键词匹配，从 Mooncell `servant_ids`（图鉴编号→内部 ID）补录；男性/女性/普通池不混配；有歧义/匹配不到保持空，不覆盖 Atlas 已有值 |
| `available` | 可选。官方公告「召唤对象从者」明确列出的**池内可获得从者**（含 4★/3★）；仅特殊池补录。不是 UP 名单，不改变 `featured`。未补录的条目不写该字段（消费端默认空） |

`available` 的口径：

- 只收官方公告【召唤对象从者】一栏**逐一列名**的从者，按内部从者 ID 存完整名单（含 4★/3★）；
- 公告用「所有★3（R）从者」等概括、未逐一列名的通用低星不展开；
- 官方明确排除的从者不写入（如英灵极点排除 4★ BB/玛修）；
- 特殊池的 `featured` 保持 Atlas 的 `[]`（官方说明从者不是推荐召唤对象），`available` 与 `featured` 分开表达；
- 同一期按日程替换的卡池若官方说明「从者召唤对象共通」，各 `gachaId` 写同一份名单。

## 维护方式

- 2026 年特殊池先补在 `overrides/gacha_available.json`：`{gachaId: [从者ID, ...]}`；
- 单池 UP 名单经人工核对后补在 `overrides/gacha_featured.json`：`{gachaId: [从者ID, ...]}`；人工名单优先级最高，用于覆盖 Atlas/Mooncell 缺失或错误的单池名单（如日替单 UP、活动名单误写为多从者）。不要用池名/别名文本推断来替代它；
- 名单来自国服官方公告（B 站公告正文）与 Mooncell 卡池页 `推荐召唤从者` 的交叉核对；
- 新增特殊池/复刻时只改 upstream `overrides/gacha_available.json`，再跑
  `python3 scripts/gen_machine_data.py` 生成 `data/gacha_ids.json`；
- 下游 FGOUID 的 `gacha_names.available` 由 `tools/sync_gacha_ids.py` 同步，不手改数据库。
- 2016～2019 早期国服池：Atlas CN 导出缺少部分 gachaId；`overrides/gacha_extra.json` 收 Chaldea `mstGachaCNExtra.json` 的 117 条 id/名称/时间（只增不改 Atlas），`featured` 仍按上面规则由 Mooncell 兜底；匹配不到保持空。
- 公开来源调查结论（2026-12-31）：Atlas CN/JP `mstGacha`、Chaldea `mstGachaCNExtra`、Mooncell 已结束卡池与 GitHub 上的 Chaldea/FGO 数据仓库都没有更早的完整 UP 结构化数据；账号抽卡记录里仍出现的早期 5 位旧 gachaId（多为剧情/日常池）在可获得的公开数据中查不到名称/UP，暂不强行补录。
