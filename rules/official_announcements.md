# 官网公告契约（`data/official_announcements.json`）

给下游（FGOUID `fgo活动` / `fgo卡池`）使用的官网公告清洗结果。生成脚本：
`scripts/fetch_official_announcements.py`，已登记到 `scripts/sync_all.py` 的 `official` 步骤。

## 数据源

- 唯一来源：B 站 FGO 官网公告 API（`api.biligame.com`）：列表接口抓最近 `--pages` 页
  （默认 12 页 × 50 条），列表缺日期/横幅时补抓详情页；失败保留旧文件，不写半截数据。
- **只认官网公告**：不用 Atlas/Mooncell 的预估/日服数据；官网没写日期就留空，不推算。
- FGOUID 维护公告订阅推送仍由 FGOUID 自己的定时扫描处理（只推维护），不读这份数据。

## 产物

```json
{
  "schema_version": 1,
  "built_at": "YYYY-MM-DD",
  "source": "official",
  "events": [{"id","kind","title","raw_title","start_at","end_at","detail_url","banner_url","source"}],
  "gacha":  [{"id","kind","title","raw_title","start_at","end_at","detail_url","banner_url","source"}]
}
```

- `events` 的 `kind` 为 `event`（活动）或 `maint`（维护）；`gacha` 为卡池公告。
- `title` 是清洗后的展示名，`raw_title` 是官网标题原文；`start_at`/`end_at` 为 `YYYY-MM-DD`（或空）。
- 只保留最近 365 天（按结束时间 → 开始时间 → 公告时间判断）。

## 分类与清洗规则

1. **排版清洗**只去【限时】等前导标签、外层引号、结尾感叹号/标点、多余空白；不改文字。
2. **不收录**：「介绍…推荐召唤内容/详情」说明公告；赠送礼装、兑换券、交换获得、礼包、补偿等福利公告；
   带 PV/预告/公开中/维护后/维护前字样且非正式公告的预告。
3. **正式开幕公告**：官网列表标「公告/维护」但标题为非 PV 的「开幕/开启/开放/登场」
   （如「第2部 终章」开幕）按活动收录，保留官网起止日期。
4. **维护公告**：`kind=maint`；「维护后开幕/维护前」且非维护公告/停机的标题不收。
5. **卡池**：官网列表分类为「召唤」且标题含推荐召唤/召唤（排除说明公告）。
6. **日期解析**：从正文「时间/活动期间」段取主时段（跳过领取/交换/预约等标签）；
   列表正文截断时补抓详情页；标题里的日期作为维护公告兜底；不猜日期。

## 合并与重写

- 与已有 `data/official_announcements.json` 合并：
  - 旧归档里仍在本次列表 ID 集合中、但本次分类不再收录的条目会被移除（清理旧误分类）；
  - 已从官网列表消失、但仍在一年保留期内的旧条目继续保留。
- 当前列表条目复用旧归档的日期/横幅；仍缺日期或横幅才补抓详情页，减少无意义请求。
- **无变化不重写**：`schema_version`/`source`/`events`/`gacha` 与旧文件一致时（只差 `built_at`）
  不写文件、不更新 `artifacts_meta.json`，避免每日制造空提交。
- 写入采用临时文件替换；同时更新 `artifacts_meta.json` 的
  `official_announcements.json` 条数/时间。
- 该步骤是 `sync_all.py` 的 **soft 步骤**：B 站公告接口偶发失败不阻断其余数据同步，
  沿用旧公告数据（与旧实现一致）。

## 下游

- FGOUID `tools/sync_official.py` 校验 `schema_version=1` 后导入 `fgo.db` 的
  `official_events` / `official_gacha`，并拒绝缺失/坏契约。
- 展示口径、日历/卡池卡片规则见 FGOUID `docs/modules/gacha-event.md`。

## 验证

- `scripts/test_official_announcements.py`：清洗/分类/排除/详情合并/归档复用/一年保留/契约校验。
- `FGO_WIKI="$PWD" .venv/bin/python scripts/fetch_official_announcements.py --check`：只校验现有契约，不联网。
- 手工：`python3 scripts/fetch_official_announcements.py --dry-run` 看抓取统计；确认 `events`/`gacha` 更新时间。
