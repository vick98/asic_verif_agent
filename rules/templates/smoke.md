# 冒烟报告模板

> 作者：vick · 邮箱：ykun@yk9811.com

对应章节模型的 `smoke`（停点 V12）。产物：`evidence/{sys}_smoke_report.md`。正文从第 2 章起，章节与顺序以 `framework/templates/chapters.yaml` 的 `smoke` 条目为准；判据见 `rules/sim.md`，交付前自检见 `rules/roles/v_regress.md`。

## 2 基础用例集

| CASE-ID | 功能点 | 目的 | 配置 | seed | 运行记录 |
|---------|--------|------|------|------|----------|
| CASE-<MOD>-001 | VP-<MOD>-001 | 基本功能 | 默认 | 1 | R0xxx |
| CASE-<MOD>-002 | VP-<MOD>-002 | 边界饱和 | WIDTH=8 | 1 | R0xxx |
| CASE-<MOD>-003 | VP-<MOD>-003 | 非法配置 | mode=2'b11 | 1 | R0xxx |
| CASE-<MOD>-007 | VP-<MOD>-007 | 背压/握手 | m_bp_en=1 | 1 | R0xxx |

写作要点：**冒烟集严格等于全部基础用例**（case catalog basic 全集，方案 §4 V12；`SM1`/`SM5`）——漏跑、替代、非基础用例混入基础 tc_list 都是违例；覆盖复位、基本功能、边界、一个错误路径、一个背压/并发场景；冒烟通常 1 个 seed；每个基础用例有 R 号。

## 3 结果

- 全部基础用例全 PASS（`scenario=smoke` 冒烟运行）；`cases_run = 基础用例数 × seed 数`；无 crash、无 `UVM_FATAL`、无超时。
- 记运行记录号、工具/UVM 版本、TB 摘要、RTL/交付包摘要；不抄日志。
- 与 V11 自测报告的关系：自测报告未过期（平台代码未改），否则先重跑自测。

示例：6/6 PASS（R0xxx），cases_run=6，TB 摘要 9f01…，RTL 包 H-…-01。

## 4 失败与调试事项

- 失败逐条：CASE-ID、seed、首条 `TB_ERROR`、CHECK-ID、归属（rtl/refm/env/tb/spec/constraint/golden/vplan）、事项号（`item --side`）。
- 有在途调试事项即不得准入（`SM3`）；闭合后再重跑冒烟。
- 不把失败改写成"已知问题"绕过；豁免必须带 D 号。

示例：

| CASE-ID | seed | 首错 | 归属 | 事项 | 状态 |
|---------|------|------|------|------|------|
| CASE-<MOD>-004 | 1 | CK-002 exp!=act | rtl | M0xx | 在途 |

## 5 准入结论

- 结论三选一：`准入通过`（子集全 PASS、无骨架/占位、无在途事项、自测报告未过期）或 `不通过（列阻断项）`。
- 准入通过后才允许 V13 全量回归；不通过回对应停点/事项处理。
- 结论里写清"哪些风险带进 V13"（如未覆盖组合、已知限制）。
