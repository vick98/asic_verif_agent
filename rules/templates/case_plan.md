# 用例规划模板

> 作者：vick · 邮箱：ykun@yk9811.com

对应章节模型的 `case_plan`（停点 V3）。产物：`vplan_doc/{sys}_case_plan.md`。正文从第 2 章起，章节与顺序以 `framework/templates/chapters.yaml` 的 `case_plan` 条目为准；写法细则见 `rules/vplan.md`，交付前自检见 `rules/roles/v_plan.md`。

## 2 用例编号规则

- `CASE-<MOD>-NNN`：MOD 与 VP-ID 的 MOD 一致，NNN 三位全局唯一、不复用；replay 用例加后缀 `-R<n>` 并标 `source: replay`。
- 用例文件：`testbench/<dut>/tc/<dut>_<case>_test.sv`；类名与文件名一致；类体有 `` `uvm_component_utils ``。
- 用例清单：`tc/tc_list.svh` 列全部 CASE-ID；聚合 test（`<dut>_tc_all`）按清单顺序执行。
- 一个测试点一用例；同一功能点的不同边界/异常拆成不同 CASE-ID；跨功能点的组合场景单列并注明主 VP。

示例：`CASE-<MOD>-001`（basic）、`CASE-<MOD>-002`（saturation）、`CASE-<MOD>-003`（illegal_cfg）……

## 3 用例规划

表头列固定为 `CASE-ID | 功能点 | 场景 | 类型 | 配置 | 约束 ID | 判据 | 覆盖 bin | 优先级 | 种子策略 | 状态`（与 `chapters.yaml` 的 `columns:` 一致）。

| CASE-ID | 功能点 | 场景 | 类型 | 配置 | 约束 ID | 判据 | 覆盖 bin | 优先级 | 种子策略 | 状态 |
|---------|--------|------|------|------|---------|------|----------|--------|----------|------|
| CASE-<MOD>-001 | VP-<MOD>-001 | 基本乘加，随机操作数 | random | 默认配置 | R001 | scb+sva | cg_<feature>.cp_<name>.<bin> | P0 | 3 seed，进签核 | 未开始 |
| CASE-<MOD>-002 | VP-<MOD>-002 | 边界：最大正/负饱和 | directed | WIDTH=8 | — | scb+golden | cg_<feature>.cx_<a>_<b> | P0 | 1 seed | 未开始 |
| CASE-<MOD>-003 | VP-<MOD>-003 | 非法配置写入 | directed | mode=2'b11 | R006 | sva | cg_<feature>.cp_<name>.err | P1 | 1 seed | 未开始 |
| CASE-<MOD>-004 | VP-<MOD>-001 | 压力：连续 10 万次长随机运算 | random | 默认配置 | R001 | scb | cg_<feature>.cp_<name>.stress | P0 | 1 seed × 10 万笔，进签核 | 未开始 |

写作要点：类型只取 `directed/random/c_model_compare/sva_only/replay`；随机行必须引已登记约束 ID；判据取 `scb/sva/golden/c_model` 组合；配置写配置轴取值；种子策略写 seed 数、是否进签核、失败是否归档；状态由执行回填（未开始/进行中/通过/失败/豁免）。

**层级与基础基线（方案 §7）**：可加 `层级` 列（basic/advanced/enhanced/directed），与"类型"（激励方式）分开写；机器源是 `vplan_doc/{sys}_case_catalog_base.yaml`（`cases:` 列表，`case/tier/bin/…`），参数矩阵每行一个用例、每列一个参数（固定/半随机/全随机，集合 ⊆ 公共合法域）。V3 只强制 basic 完整；进阶/增强/定向进 `case_iterations/IT-*.yaml` 与 `testbench/{dut}/tc/it/`，不回改本基线。PASS/FAIL 与最近结果不回写本文件（由运行记录与追溯矩阵派生）。

**风险与视角联动**：本表不加"风险"列——功能点风险以 vplan 功能点清单的"风险"列为准（`chapters.yaml` 列模型只读，两表以 VP-ID 关联）。vplan 里 `风险=高` 的功能点，这里必须再有一条"压力/长随机"视角用例：在"场景"列标注 `压力/stress/长随机`（类型取 `random`=长随机或 `directed`=压力），`VC6` 读场景/类型/配置/种子策略列机械核对；`VC5` 的边界/异常口径不变，两条独立阻断。

## 4 边界与异常

- 每个功能点至少一条边界用例或一条异常用例（或豁免，带 D 号）：边界含最大/最小/零/满量程/单拍背靠背；异常含非法配置、背压、复位中途、错误注入、超时。
- 高风险功能点（vplan 功能点清单 `风险=高`）另需一条压力/长随机视角用例（见第 3 章"风险与视角联动"），缺项 `VC6` 阻断。
- 每条写：场景条件、激励、期望、对应 CASE-ID、覆盖 bin。
- 缺项逐条列"缺口 + 计划（基础集回基础用例目录 / 迭代项登记进 case_iterations）"，不允许静默。

示例：

| 功能点 | 边界/异常 | 期望 | CASE-ID | 状态 |
|--------|-----------|------|---------|------|
| VP-<MOD>-002 | 最大正数 + 最大正数 | 饱和到上界，不溢出 | CASE-<MOD>-002 | 未开始 |
| VP-<MOD>-003 | mode=2'b11 | 配置拒绝，SVA 报错，状态保持 | CASE-<MOD>-003 | 未开始 |
| VP-<MOD>-007 | 背压 8 拍 | 输出保持、valid 不丢 | CASE-<MOD>-007 | 未开始 |

## 5 追溯矩阵

与 `vplan_doc/{sys}_trace_matrix.md` 同源（矩阵由脚本生成，本节只写摘要口径或镜像表）。表头列固定为 `功能点 | 来源 | 用例 | 覆盖 bin | 最近结果 | 状态 | 断点`。

| 功能点 | 来源 | 用例 | 覆盖 bin | 最近结果 | 状态 | 断点 |
|--------|------|------|----------|----------|------|------|
| VP-<MOD>-001 | A001 | CASE-<MOD>-001 | cg_<feature>.cp_<name>.<bin> | R0xxx PASS | 闭合 | — |
| VP-<MOD>-007 | TP-07 | CASE-<MOD>-007 | cg_<feature>.cx_<a>_<b> | — | 缺口 | 缺背压用例，迭代补 |

写作要点：状态只允许 `闭合/豁免（D 号）/缺口`；`最近结果`只取最近全量回归（`scenario=sys`、不带 `--tc`）；缺口必须在断点列写原因与下一步；矩阵不手改。
