# 战斗形象（battle forms）数据规则

> 适用范围：`data/ascension.json` 的 `forms` 字段（FGOUID 的 `svt_forms` 表）。
> 生成脚本：`scripts/gen_machine_data.py`。

## 口径（与 Mooncell 特性/属性页对齐）

- **形态**：每个从者 3 个阶段（`战斗形象「第1阶段」`/`第2阶段`/`第3阶段`）+ 每个灵衣（`战斗形象「灵衣名」`）。
  Atlas `asc` 0→第1阶段、1/2→第2阶段、3/4→第3阶段；同一阶段的 asc 行合并。
- **显示**：`战斗形象「第1阶段」` / `战斗形象「穿刺兔女郎」`；所有形态都命中条件时不显示形态角标。
- **数据源**：形态/特性/属性以 **raw JP 最新数据**为准（CN 仅补 JP 缺失）；灵衣显示名称取 Mooncell
  `data/costumes.json`（灵衣一览）。Mooncell 特性页用于人工校准，不代替 raw 判定。
- **必须处理**：`ascensionAdd.attribute` 的 ascension/costume 属性覆盖（如 U-奥尔加玛丽 asc3/4 → 人、
  响&千键 asc3/4 → 星）、`traitAdd` 追加特性对所有形态生效、`havingAnimalsCharacteristics` → 兽科从者、
  `demonicBeastServant` → 魔兽型从者。
- **特殊形态**：
  - 亨利·杰基尔＆海德（cno 81）：Mooncell 特性页写成 `灵基为〔杰基尔〕` 与 `战斗形象「未知灵基11」`
    （海德形态 600710 的基础+灵衣合并），生成脚本显式拼出这两个特殊形态；Jekyll 灵衣为
    `战斗形象「小红帽＆大坏狼」`。
  - U-奥尔加玛丽：#444 的 asc3/4 属性由 raw 覆盖为「人」，不再视为星属性。
- **已知 Mooncell 人工错误**：`副属性：星` 页面把 #413 苍崎青子列入，但其人物页/`副属性：人`页和
  raw 均为「人」；`scripts/gen_bond_bonus_data.py` 显式剔除，不写入 `bond_bonus_svt.json`。

## 校验

- `python3 scripts/gen_machine_data.py --check` 通过；`ascension.json` 的 `forms` 覆盖 487 位 canonical 从者。
- 2026-12 对 8 张羁绊加成礼装涉及的 9 个特性/属性页人工比对：除已知 Mooncell #413 错误外，
  Mooncell 持有名单与 Atlas raw JP 逐形态结果一致；34 条「部分条件时持有」的阶段/灵衣标签全部一致。
