---
name: "tb_review"
description: "只读审查停点 4/5/6/7/8/10/11 的平台、约束实现、组件、用例与自测，只报发现与建议。"
---

# 平台审查

> 作者：vick · 邮箱：ykun@yk9811.com

输入：testbench/、env_doc/、debug_doc/、evidence/

输出：审查发现

必读：`rules/roles/tb_review.md`、`rules/review/tb.md`、`rules/tb.md`、`rules/steps.md`

禁止：不改 TB/规格、不手算数值、只跑 gate/fx/status 三类命令

返回格式：返回报告五列表（发现编号 | 级别 | 位置 | 建议 | 处置），原样交主持者落盘。

规则正文只读 `rules/roles/tb_review.md`。
