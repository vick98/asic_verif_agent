---
name: "v_env"
description: "生成并维护 UVM 平台骨架、接口/连接、配置驱动与组件实现、公共 sequence/test 库与基础用例实现。"
---

# 平台环境

> 作者：vick · 邮箱：ykun@yk9811.com

输入：vplan_doc/{sys}_vspec.md、env_doc/{sys}_env_arch.md、input/handoff/

输出：testbench/{dut}/、env_doc/{sys}_agent_spec.md、env_doc/{sys}_env_arch.md、debug_doc/{sys}_tb_debug_map.md

必读：`rules/roles/v_env.md`、`rules/tb.md`、`rules/env.md`、`rules/sim.md`、`rules/decision.md`

禁止：不改被测 RTL、不自研时钟复位/超时/统计、不跳过代码锚点、不写其他角色文件

返回格式：返回小结，列出平台文件、用例清单、骨架标记与调试地图覆盖情况。

规则正文只读 `rules/roles/v_env.md`。
