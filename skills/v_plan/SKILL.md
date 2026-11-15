---
name: "v_plan"
description: "读交付包，写功能点、验证方案、环境架构、用例规划与追溯矩阵。"
---

# 验证计划

> 作者：vick · 邮箱：ykun@yk9811.com

输入：input/handoff/、input/{sys}_handoff.yaml

输出：vplan_doc/{sys}_vplan.md、env_doc/{sys}_env_arch.md、vplan_doc/{sys}_case_plan.md、vplan_doc/{sys}_trace_matrix.md

必读：`rules/roles/v_plan.md`、`rules/methodology.md`、`rules/vplan.md`、`rules/templates/vplan.md`、`rules/templates/case_plan.md`、`rules/decision.md`

禁止：不写平台代码、不手算位宽、不改开发框架产物、不跳过范围外条目

返回格式：返回小结，列出功能点数、用例规划数、追溯缺口和待点选项。

规则正文只读 `rules/roles/v_plan.md`。
