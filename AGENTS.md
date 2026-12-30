# AGENTS.md — fgo-wiki AI/维护者约束

fgo-wiki 是 FGOUID 的上游数据仓库（Atlas/官网 → raw → entities/data/references）；
完整跨仓库开发流程以 FGOUID 的 `docs/DEV-WORKFLOW.md` 为准（同工作区：`../FGOUID/docs/DEV-WORKFLOW.md`；独立环境看 FGOUID 仓库）。

## 强制规则

- **主检出目录 `~/fgo-wiki` 保持 `main`**：每日 20:00 的 `scripts/daily_sync.py` 会在这里同步、生成数据提交并推送 `main`（FGOUID 只消费已推送的 `main`）。功能/bug 用 `git worktree` 短分支开发，不能长期占用主检出。
- **文档/契约先行**：改生成规则或字段，先改 `rules/`、`README.md`、schema/契约文档与测试，再改生成脚本。
- **数据提交独立**：`data/`、`entities/`、`references/` 的生成结果用 `data:` 单独提交；不要把每日脏数据、缓存、`raw/` 或临时文件混入功能提交。
- **Mila 帮助目录**：`help/fgouid/` 是 FGOUID `docs/mila-help/` 的导出镜像，供 Mila 只读使用；不要手改导出文件，改源后从 FGOUID 导出并作为普通文档提交。`help/` 不加入 `scripts/daily_sync.py` 的 `DATA_PATHS`，也不混入 `data:` 提交。
- **门禁全绿再合并**：
  ```bash
  FGO_WIKI="$PWD" .venv/bin/python scripts/gen_material_drops.py --check
  FGO_WIKI="$PWD" .venv/bin/python scripts/gen_servant_materials.py --check
  FGO_WIKI="$PWD" .venv/bin/python scripts/fetch_official_announcements.py --check
  FGO_WIKI="$PWD" .venv/bin/python -m unittest scripts.test_material_drops scripts.test_generate_resources scripts.test_gacha_ids scripts.test_servant_materials scripts.test_official_announcements scripts.test_daily_sync scripts.test_db_contracts scripts.test_gacha_probability
  .venv/bin/python scripts/check_sensitive.py
  ```
  另执行一次 pre-commit 钩子配置：`git config core.hooksPath .githooks`。
- **不提交敏感信息**：用户名/本机路径、账号/QQ/UID、密钥、cookie、token 不进仓库；文档用占位符，测试用合成标识。
- **跨仓库顺序**：wiki 文档/契约 → wiki 代码+测试 → wiki 数据提交（`data:` 独立提交，推送 `main`）→ FGOUID 文档 → FGOUID 代码+测试 → FGOUID 数据库产物发布（Release + 运行时 DB，不提交 FGOUID master）。
- **禁止**：force push 默认分支、擅自重写历史、擅自打 tag 或删除生产数据；不绕过敏感门禁/CI。
- 日常工作流、合并/推送/部署/回滚细节见 FGOUID `docs/DEV-WORKFLOW.md` 与 `docs/RELEASE.md`。
