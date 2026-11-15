---
name: "v_cov"
description: "写覆盖率计划/模型，收集与合并覆盖率，做覆盖洞归因与增强。"
---

# 覆盖率

> 作者：vick · 邮箱：ykun@yk9811.com

输入：vplan_doc/、cov_map.yaml、testbench/{dut}/

输出：cov_doc/{sys}_cov_plan.md、cov_doc/cov_map.yaml、testbench/{dut}/cov/、evidence/{sys}_cov_report.md

开工检查（preflight，逐项确认后再动工）：开工前确认工具可用（仿真/覆盖率命令与剖面能跑，缺什么先报主持者）；空结果≠通过（覆盖率库或报告缺失/为空按数据缺失处理并写明，不判达标）

必读：`rules/roles/v_cov.md`、`rules/cov.md`、`rules/sim.md`、`rules/decision.md`

禁止：不下调阈值、不手算覆盖率数字、不跳过未覆盖归因

返回格式：返回小结，列出功能点/bin 映射、覆盖率数字来源、洞口与补用例/豁免建议。

规则正文只读 `rules/roles/v_cov.md`。
