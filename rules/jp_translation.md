# JP-only 从者中文试译规则

> 建立：2026-12-16。适用于「日服 raw 存在、国服 raw 不存在」的日服先行从者（JP-only）。
> 本文是 `scripts/jp_translation.py` / `scripts/gen_jp_translations.py` 的契约说明；
> 数据契约总表见 [`../SCHEMA.md`](../SCHEMA.md)，生成流程见 `scripts/sync_all.py`。
> 跨仓库新从者上线流程（API 监控/新 ID/试译/人工修正/`daily_sync`/验证/提交边界）见 FGOUID 文档 `/home/user/fgo/FGOUID/docs/NEW-SERVANT-FLOW.md`。

## 1. 范围与硬边界

- **对象**：`raw/servants/JP/<id>.json` 存在、`raw/servants/CN/<id>.json` 不存在，且 `collectionNo > 0` 的从者（当前 30 位）。
- **不修改 raw**：`raw/` 只是数据源；试译只改展示/卡片投影与缓存。
- **不改变国服进度**：`cn_released` / `国服实装` 仍由官方 CN raw 是否存在决定，试译一律不算已实装。
- **官方 CN 优先**：一旦 CN raw 出现，`gen_servant_cards.py` 不再生成 `CN_TL`，canonical 使用官方 CN；缓存中旧条目保留并标
  `superseded: true`（供清理），人工覆盖保留。
- **覆盖范围**：
  - 从者名、持有技能名/说明、宝具名/说明、追加技能名/说明、职阶技能名/说明；
  - 展示残余补译（`display`）与函数弹窗标签（`funcPopupText`），如 `アーツアップ`、`**クリティカル発生アップ**`。
- **不覆盖**：资料/语音（canonical 只输出日文原文，不生成中文段）、羁绊礼装文本、`data/traits.json` / `data/tokou.json` 中
  JP-only 名称、数值表（数值由原 JP raw 的函数计算，绝不按译文重算）。

## 2. 来源优先级（高 → 低）

1. **官方 CN raw**：存在时直接使用，不再生成 CN_TL。
2. **人工覆盖** `overrides/jp_servant_translations.json`（审核/人工译名，优先级最高）。
3. **已有缓存** `data/jp_translation_cache.json`（`jp_hash` 与当前 JP 原文字段一致才生效）。
4. **翻译记忆（TM）**：从现有官方 CN/JP raw 对齐文本/术语（`scripts/jp_translation.py::TM`）。
5. **离线 AI 补全**：OpenRouter（默认 `deepseek/deepseek-chat`，`JP_TRANSLATION_MODEL` 或 `--model` 可改），
   按批翻译、结构校验，未通过项带错误原因重试最多 2 轮。
6. **日文回退**：以上均无有效译文时保留 JP 原文，不编造中文。

AI 只在离线生成缓存时调用：同步默认 `--no-ai`；只有环境变量 `JP_TRANSLATION_AI=1` 才允许 `sync_all.py` 的
`jp_translations` 步骤调用 AI，需要 `OPENROUTER_API_KEY`。缓存无变化时不重写 `generated_at`。

## 3. 文件与字段契约

### 3.1 人工覆盖 `overrides/jp_servant_translations.json`

```json
{
  "schema_version": 1,
  "servants": {
    "<sid>": {
      "fields": {
        "<field_key>": {"cn": "译文", "jp": "原文（可选）", "jp_hash": "20位sha256", "method": "human", "reviewed": true}
      }
    }
  },
  "display": {
    "<JP 展示行>": {"cn": "中文展示行", "method": "human", "reviewed": true}
  }
}
```

- `jp_hash` 可选；缺失时用 `jp` 原文比对，二者都不匹配则人工覆盖失效并记入报告。
- 人工条目不写入缓存自动生成的 `entries`（缓存只保存可再生成的 TM/AI 结果）；`display` 人工条目由解析器优先使用。

### 3.2 缓存 `data/jp_translation_cache.json`

```json
{
  "schema_version": 1,
  "generated_at": "ISO 时间",
  "entries": {
    "<sid>": {
      "<field_key>": {"jp": "JP 原文", "jp_hash": "20位sha256", "cn": "中文译文", "method": "tm|ai"}
    }
  },
  "display": {
    "<JP 展示行/标签>": {"cn": "中文", "method": "human|tm|ai"}
  }
}
```

- `jp_hash = sha256(jp 原文字段)[:20]`；JP 原文更新后旧译文自动失效，等待重新生成。
- 缓存只存实际可用的 TM/AI 字段；`method=human` 的条目在写入新缓存时被剔除（人工覆盖独立保存）。
- `display` 以原始展示文本/标签为 key，仅整行匹配；未命中的残余行由 `gen_jp_translations.py --report` 列出。
- 已实装旧从者的缓存条目保留并标 `superseded: true`，用于避免同步时误删历史译文；可另行清理。

### 3.3 稳定字段 key

- 从者名：`servant:name`
- 持有技能：`skills:<skill_id>:name` / `skills:<skill_id>:detail`
- 宝具：`nps:<np_id>:name` / `nps:<np_id>:detail`
- 职阶技能：`classPassive:<skill_id>:name` / `classPassive:<skill_id>:detail`
- 追加技能：`appendPassive:<skill_id>:name` / `appendPassive:<skill_id>:detail`

key 使用 raw 内部 ID，不用数组下标，避免 raw 字段顺序变化把译文错配到别的技能。

## 4. 结构校验（硬性）

`validate_translation` / `validate_display_line` 校验失败即不采用：

- 数字/百分比（含小数）的数量与顺序必须与原文一致；
- `{{...}}` 占位符必须逐字保留、顺序一致；
- `〔〕`、`< >` 括号与 `＆`、`＋`、`+` 分隔符数量一致；
- 换行数量一致；
- 名字类必须保留结尾阶级/等级（如 `EX`、`A`、`B+`、`-`）；
- 译文不得残留日文假名（专名也别靠假名混过关）；
- 展示行额外保留 Markdown 标记 `**`、`|`、`[[`、`]]`、`###` 的数量。
- 人工覆盖或缓存条目未通过校验/哈希不匹配时不生效（报告中列出），不静默使用坏译文。

## 5. 投影规则

### 5.1 Canonical MD（`scripts/gen_canonical_servants.py` + `scripts/canonical_v2.py`）

- 先由 `generate.py` 生成 JP MD，再用 `translate_jp_md` 只替换展示文本，保留数值/表格/资源行，避免拿译文重跑数值匹配。
- 标题：`# 中文译名｜日文原名`；基础信息写 `- 中文名：…（日服试译，非官方）`。
- 持有技能/宝具/追加技能/职阶技能：`- 中文说明（日服试译）：…` 并保留 `- 日文说明：…`；
  标题/进度仍以官方 CN 判断（试译时 `国服实装 ❌ 未实装`）。
- 资料/语音：不纳入试译，只保留 `### 日文` 段落；不把日文标成中文。
- `translate_jp_md` 跳过 `资料`、`语音`、`视觉资源`、`材料需求`、`进度`、`数值` 区段。

### 5.2 从者卡契约 `data/servant_cards.json`（`gen_servant_cards.py` + `card-render/build_data.py`）

- JP-only 且存在有效试译时，`regions` 输出 `CN_TL`（`translated: true`）+ `JP`；**不伪造 `regions.CN`**。
- `CN_TL` 由 `translated_raw()` 替换字段后解析，数值仍按原 JP raw 计算；`name_jp` / 技能 `name_jp` 还原为 JP 原文，
  素材/图标继续使用 JP 资源（下游 `CN_TL` 的 `_region` 也设为 JP 以避免 CN 素材 404）。
- 官方 CN 存在时不生成 `CN_TL`；`CN` 优先，`JP` 原文始终保留。

## 6. 同步与命令

`scripts/sync_all.py` 顺序：抓取 JP → `jp_translations`（缓存）→ canonical → `servant_cards` → 其它契约。
`jp_translations` 属于 `SOFT_STEPS`：失败不阻断主同步，但需看报告补齐。

常用命令：

```bash
cd /home/user/fgo-wiki
python3 scripts/gen_jp_translations.py --report                 # 看覆盖与残余（不调用 AI、不写缓存）
python3 scripts/gen_jp_translations.py --report --no-ai
python3 scripts/gen_jp_translations.py --apply --no-ai         # TM + 已有缓存，写缓存
python3 scripts/gen_jp_translations.py --apply                 # 需要 OPENROUTER_API_KEY，可用 --sid 限定从者
python3 scripts/gen_canonical_servants.py --ids <id>
python3 scripts/gen_servant_cards.py
FGO_WIKI=/home/user/fgo-wiki .venv/bin/python scripts/test_jp_translation.py
```

FGOUID 下游按 `tools/sync_all.py` / `tools/sync_from_wiki.py` / `tools/sync_cards_all.py` 同步；
下游契约与标识见 FGOUID `docs/modules/wiki-data.md` §6.10。

## 7. 维护检查表

- [ ] 人工译名/覆盖修改后带 `reviewed`，并更新 `jp_hash`（或保证 `jp` 字段是当前原文）。
- [ ] 运行 `--report --no-ai` 看未覆盖字段、展示残余、失效人工项。
- [ ] `--apply --no-ai` 后检查缓存差异；`generated_at` 仅在内容变化时更新。
- [ ] 再生成 canonical MD / `servant_cards.json`，确认没有假名残留、标题带 `# 中文名｜日文名`、状态仍是未实装。
- [ ] 官方 CN 实装后确认语音/资料原文保留、出卡不再带试译标识、旧缓存 `superseded`。
- [ ] 不要把 `raw/`、提交产生的大量缓存/数据变更和无关文件混在一起提交。
