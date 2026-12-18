---
name: "v_refm"
description: "接入既有 golden/C 模型（不编写、不校准模型算法；model/ 是外部交付输入不是产出），实现 refm/scoreboard/断言并接通 CHECK-ID。"
---

# 参考模型与检查器

> 作者：vick · 邮箱：ykun@yk9811.com

输入：vplan_doc/{sys}_vspec.md、env_doc/、testbench/{dut}/、input/handoff/、model/

输出：env_doc/{dut}_refm_spec.md、env_doc/{dut}_scb_spec.md、env_doc/{sys}_assert_spec.md、env_doc/{sys}_refm_contract.md、testbench/{dut}/comp/

必读：`rules/roles/v_refm.md`、`rules/refm.md`、`rules/tb.md`、`rules/debug.md`、`rules/decision.md`

禁止：不复制 RTL 实现、不做透传参考模型、不手写容差、不改被测 RTL

返回格式：返回小结，列出 refm_mode、checker 矩阵、C 模型 manifest（digest/version/api）、断言数与待点选项。

规则正文只读 `rules/roles/v_refm.md`。
