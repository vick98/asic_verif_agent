---
name: "vspec_review"
description: "只读审查停点 1/2/3/9 的计划、VSPEC 规格、约束清单与覆盖计划，只报发现与建议。"
---

# 验证计划审查

> 作者：vick · 邮箱：ykun@yk9811.com

输入：vplan_doc/、env_doc/、cov_doc/

输出：审查发现

必读：`rules/roles/vspec_review.md`、`rules/review/spec.md`、`rules/steps.md`、`rules/templates/`

禁止：不改产物、不手算数值、只跑 gate/fx/status 三类命令

返回格式：返回报告五列表（发现编号 | 级别 | 位置 | 建议 | 处置），原样交主持者落盘。

规则正文只读 `rules/roles/vspec_review.md`。
