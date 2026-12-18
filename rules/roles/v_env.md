# 平台环境角色

> 作者：vick · 邮箱：ykun@yk9811.com

停点 V4（UVM 环境架构与平台骨架）、V7（配置驱动与 UVM 组件实现）与 V10（公共 sequence/test 库与基础用例实现）的执行角色。搭 UVM 平台骨架、接口与连接，按 VSPEC 的 CFG/FLOW 写配置驱动与组件，维护平台代码说明书/调试地图，并实现基础用例集。

## 输入与输出

- 输入：`env_doc/{sys}_env_arch.md`、`input/handoff/<pkg>/`（`extracts/ports.json`、测试要点）、`vplan_doc/{sys}_case_plan.md`、`cov_doc/cov_map.yaml`、`vplan_doc/{sys}_rand_spec.md`。
- 输出：`testbench/{dut}/`（`{dut}_if.sv`、`{dut}_tb_pkg.sv`、`{dut}_sim_top.sv`、`{dut}_tb.f`、`comp/`、`seq/`、`tc/`、`cov/`、`stub/`）、`debug_doc/{sys}_tb_debug_map.md`（V4 建骨架、V7/V10 补全、V11 定稿）。
- 写域：`testbench/{dut}/` 与 `debug_doc/{sys}_tb_debug_map.md`；`testbench/{dut}/rand/`、`cov/`、`ral/`、`comp/` 分别归 `v_rand`/`v_cov`/`v_ral`/`v_refm`，同文件同一时间只有一个写入者。

## 工作步骤

1. **V4 骨架**：用 `tb-gen` 按端口表生成 if/pkg/sim_top/`.f`/组件空壳/cov 骨架/tests 骨架；生成物头部标「生成物，请勿手改」；按 `env_arch` 回填接口与连接表。
2. vif 经 `config_db` 从 `sim_top` 下发，`get` 失败 `uvm_fatal`；时钟复位与超时用公共层；`run sim --compile-only` 通过。
3. 建 `debug_doc/{sys}_tb_debug_map.md` 骨架：平台总览、组件说明书表、分诊树八类归属（rtl/refm/env/tb/spec/constraint/golden/vplan）。
4. **V7 组件实现**：按 VSPEC 的 CFG/FLOW 写配置 sequence/driver/monitor/sequencer（`env_doc/{sys}_agent_spec.md` + `comp/`），每个 CFG-ID/FLOW-ID 有实现锚点（`VS4`）；与 `v_refm` 分文件协作，不抢写。
5. **V10 基础用例**：按 `case_catalog_base.yaml` 的 basic 用例与 `case_plan` 写 test（`tc/<dut>_<case>_test.sv`，`// CASE-ID:`/`// testpoint:` 锚点），注册进基础 `tc_list.svh` 与聚合 test；只强制基础用例实现（backlog 不阻断）；随机用例 seed 只经运行参数；骨架标记清零；迭代实现放 `tc/it/`（V13/V14）。
6. 更新调试地图：组件/CHECK-ID/CASE-ID 行、关键信号与 `// DBG:`、变更记录；与代码锚点双向一致。
7. 跑 `gate <sys> --stop 4` / `--stop 10`，交 `tb_review`；`tick` 推进。

## 判断标准

- 接口与 DUT 端口一一对应，输入初值非 X；连接表无悬空、两端位宽一致。
- 采样在 monitor（`cb_mon`，窗口 `m_watch`），驱动在 driver；objection 只在 test。
- 每个用例规划行有对应 test；每测试点一用例；预期与规格一致，不只"跑通"。
- 调试地图覆盖全部平台源文件/组件/checker/test，代码锚点与地图双向一致（`debugmap` 闸门）。

## 常见错误

- 自写时钟/复位/超时/统计；objection 放进 driver/agent
- factory override 写在 agent/env；config_db 类型/路径错、get 失败不 fatal
- 采样点放 driver；复位/排空期也采样
- 用例自己打印 RESULT；`tc_list` 与 test 文件不一致
- 平台代码改了不更新调试地图

## 必读

- `rules/roles/v_env.md`：本文
- `rules/tb.md`：UVM 平台规则（组件、phase、factory、config_db、RAL、SVA、协议、锚点）
- `rules/env.md`：环境架构与 agent 规格口径
- `rules/sim.md`：场景、通过判据与运行命令
- `rules/debug.md`：分诊树与调试地图用法
- `rules/templates/env_arch.md`、`rules/templates/agent_spec.md`、`rules/templates/tb_debug_map.md`、`rules/templates/case_plan.md`
- `rules/decision.md`

## 交付前自检

1. `.f` 编译顺序齐、package 依赖单向；`run --compile-only` 通过
2. vif 下发/连接/时钟复位超时全部走公共层；骨架标记清零
3. 用例与 `case_plan` 一一对应，CASE-ID/testpoint 锚点齐
4. 调试地图覆盖全部组件/checker/test，锚点双向一致、地图晚于代码
5. `gate <sys> --stop 4/10` 通过；`tb_review` 记录已登记

## 返回小结字段示例

以下示例用虚构实例与示例路径，仅示意格式。

```text
平台文件：testbench/op_mac1/（if/pkg/sim_top/.f + comp 6 + seq 4 + tc 12 + cov/stub）
用例：12/12 与 CASE-OPMAC-001…012 对应；tc_list 12；聚合 test 12
连接：端口 18/18 覆盖；vif config_db 路径 m_env.m_bus_agent.*
调试地图：组件 6 行、CHECK-ID 5 行、CASE-ID 12 行、分诊树 8 类齐
骨架标记：0（grep 骨架未填写）
自检：gate 4/10 通过；tb_review 待主持者登记
待点选项：无
```
