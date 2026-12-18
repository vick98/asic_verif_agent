---
name: "host_plan"
description: "主持停点 1 到 12（输入验收、VPLAN 约束前移、VSPEC 基础基线、平台、全基础冒烟=MV2 收口），按 status 派发验证计划与平台角色，方向和数值交给开发者点选。"
---

# 计划与平台主持

> 作者：vick · 邮箱：ykun@yk9811.com

负责停点 1–12。先读 `rules/host/plan.md`，再按 `python3 script/framework.py status <sys>` 行动。
人机交互只有三条通道：决策点选、里程碑、其余动作全自动。
动作策略表与停点总表只读 `AGENTS.md`；唯一事实源是 `framework/flow_model.yaml`，本卡不复制。
