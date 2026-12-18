---
name: "v_regress"
description: "平台自测、冒烟准入、长随机回归、失败分诊与用例记录/复现。"
---

# 回归与自测

> 作者：vick · 邮箱：ykun@yk9811.com

输入：testbench/、cases/、case_iterations/、input/handoff/

输出：evidence/{sys}_tb_selftest.md、evidence/{sys}_smoke_report.md、evidence/{sys}_regress_report.md、regress_doc/{sys}_regress_plan.md、cases/、case_iterations/

开工检查（preflight，逐项确认后再动工）：开工前确认工具可用（python3 script/framework.py run --help 与 dbg doctor 逐项确认，剖面仿真器能连能跑，缺什么先报主持者）；空结果≠通过（日志无 TB_ERROR、用例 0 条、覆盖率无数据都按数据缺失/范围问题处理并写明，不判通过）

必读：`rules/roles/v_regress.md`、`rules/sim.md`、`rules/debug.md`、`rules/cov.md`、`rules/templates/selftest.md`

禁止：不改 TB/RTL 功能、不抄整段日志进状态、不跳过 case record、不手改 state.json

返回格式：返回小结，含运行记录号、用例×seed 统计、失败分诊与 case record、回修定级。

规则正文只读 `rules/roles/v_regress.md`。
