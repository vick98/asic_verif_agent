---
name: "signoff_review"
description: "只读审查验证签核材料：计划闭合、冻结版本、豁免正当性与残余风险。"
---

# 签核审查

> 作者：vick · 邮箱：ykun@yk9811.com

输入：signoff/、evidence/、vplan_doc/、cov_doc/

输出：审查发现

必读：`rules/roles/signoff_review.md`、`rules/review/signoff.md`、`rules/signoff.md`

禁止：不改签核记录、不手算数值、只跑 gate/fx/status 三类命令

返回格式：返回报告五列表（发现编号 | 级别 | 位置 | 建议 | 处置），原样交主持者落盘。

规则正文只读 `rules/roles/signoff_review.md`。
