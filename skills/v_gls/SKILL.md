---
name: "v_gls"
description: "起草 GLS 计划，在网表/SDF 上跑子集回归并出报告。"
---

# 网表仿真

> 作者：vick · 邮箱：ykun@yk9811.com

输入：testbench/、input/handoff/netlist/、evidence/{sys}_regress_report.md

输出：regress_doc/{sys}_gls_plan.md、evidence/{sys}_gls_report.md

开工检查（preflight，逐项确认后再动工）：空结果≠通过（网表仿真无结果/日志为空按环境或数据问题处理并写明，不判通过）

必读：`rules/roles/v_gls.md`、`rules/gls.md`、`rules/sim.md`、`rules/debug.md`

禁止：不混功能与时序失败、不跑全量 GLS、不改被测网表/TB

返回格式：返回小结，列出网表/SDF 来源、子集、零延迟/SDF 结果、X/notifier 与豁免。

规则正文只读 `rules/roles/v_gls.md`。
