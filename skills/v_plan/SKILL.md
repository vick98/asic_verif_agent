---
name: "v_plan"
description: "读交付包，写输入验收、VPLAN（功能/清单/约束前移）、VSPEC 三类规格、基础用例目录基线与追溯矩阵。"
---

# 验证计划

> 作者：vick · 邮箱：ykun@yk9811.com

输入：input/handoff/、input/{sys}_handoff.yaml

输出：vplan_doc/{sys}_input_review.md、vplan_doc/{sys}_vplan.md、vplan_doc/{sys}_vspec.md、vplan_doc/{sys}_case_plan.md、vplan_doc/{sys}_case_catalog_base.yaml、vplan_doc/{sys}_trace_matrix.md

必读：`rules/roles/v_plan.md`、`rules/methodology.md`、`rules/vplan.md`、`rules/rand.md`、`rules/templates/vplan.md`、`rules/templates/case_plan.md`、`rules/decision.md`

禁止：不写平台代码、不手算位宽、不改开发框架产物、不跳过范围外条目

返回格式：返回小结，列出功能点数、约束清单（AC/HC）行数、基础用例数与 backlog 数、追溯缺口和待点选项。

规则正文只读 `rules/roles/v_plan.md`。
