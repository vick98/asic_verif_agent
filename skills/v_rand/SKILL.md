---
name: "v_rand"
description: "从输入文档整理随机约束，产出输入/确认表、约束代码与对账说明。"
---

# 随机约束

> 作者：vick · 邮箱：ykun@yk9811.com

输入：vplan_doc/{sys}_case_plan.md、env_doc/{sys}_env_arch.md、input/handoff/

输出：vplan_doc/{sys}_rand_input.md、vplan_doc/{sys}_rand_spec.md、testbench/{dut}/rand/

必读：`rules/roles/v_rand.md`、`rules/rand.md`、`rules/decision.md`、`rules/templates/rand_input.md`、`rules/templates/rand_spec.md`

禁止：不写死种子、不把约束写成定向值、不跳过确认表、不改其他角色文件

返回格式：返回小结，列出 R-ID 数、待确认项、对账表状态与非法组合。

规则正文只读 `rules/roles/v_rand.md`。
