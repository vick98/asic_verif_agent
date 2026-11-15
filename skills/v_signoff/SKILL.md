---
name: "v_signoff"
description: "汇总计划闭合、覆盖率、回归、断言、GLS 与残余风险，出签核记录。"
---

# 验证签核

> 作者：vick · 邮箱：ykun@yk9811.com

输入：evidence/、vplan_doc/、cov_doc/、signoff/、input/handoff/

输出：signoff/{sys}_verif_signoff.md、milestone_notes/MV3.md

必读：`rules/roles/v_signoff.md`、`rules/signoff.md`、`rules/decision.md`

禁止：不抄日志数字、不掩盖残余风险、不改上游产物

返回格式：返回小结，列出冻结五元组、闭合率、豁免与残余风险，引用运行记录号。

规则正文只读 `rules/roles/v_signoff.md`。
