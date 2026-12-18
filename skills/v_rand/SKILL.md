---
name: "v_rand"
description: "按 VPLAN 的约束清单（AC/HC）实现公共随机约束，产出约束代码与对账说明（双向对账 VPLAN）。"
---

# 随机约束

> 作者：vick · 邮箱：ykun@yk9811.com

输入：vplan_doc/{sys}_vplan.md、env_doc/{sys}_env_arch.md、input/handoff/

输出：vplan_doc/{sys}_rand_spec.md、testbench/{dut}/rand/

必读：`rules/roles/v_rand.md`、`rules/rand.md`、`rules/decision.md`、`rules/templates/rand_spec.md`

禁止：不写死种子、不把约束写成定向值、不跳过确认表、不改其他角色文件

返回格式：返回小结，列出 R-ID 数、待确认项、对账表状态与非法组合。

规则正文只读 `rules/roles/v_rand.md`。
