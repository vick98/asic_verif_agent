# 端到端流程与命令速查

> 作者：vick · 邮箱：ykun@yk9811.com

本文件是验证实例 V1–V16 的一页索引，给主持者与角色快速定位；细则以各域规则与 `rules/steps.md` 为准。停点表、动作策略表以 `framework/flow_model.yaml` 为唯一事实源，`AGENTS.md` 与 `rules/steps.md` 由 `hosts` 生成。

## 流程总览

```text
V1 验证输入包验收与输入追溯 ──┐
V2 VPLAN：功能、清单与约束   ├─ MV1 验证方案确认（点选，阻塞 V4）
V3 VSPEC：配置流程、比对节点与用例基线 ──┘
V4 UVM 环境架构与平台骨架 ──┐
V5 公共随机约束实现         │
V6 寄存器模型生成与嵌入     ├─ MV2 平台冻结与基础准入（点选，阻塞 V13；收口=V12）
V7 配置驱动与 UVM 组件实现  │
V8 既有参考模型接入与比对/断言实现 │
V9 覆盖率计划与基线模型     │
V10 公共 sequence/test 库与基础用例实现 │
V11 平台自测（pre-RTL）   ──┘
V12 全部基础用例冒烟与平台准入（MV2 收口）
V13 进阶用例迭代与覆盖分析（多轮 IT + collect）──┐
V14 增强/定向用例迭代与覆盖率准出（final）       ├─ MV3 验证签核放行（终端照抄）
V15 网表仿真（GLS）                             │
V16 最终准出与验证签核（MV3 收口）             ─┘
```

- 依赖与并行：V1→V2→V3 串行；V4 在 MV1 后启动。V5/V6/V7/V8/V9 都不互为前置（V5 依赖 V2+V4、V6 依赖 V2+V4、V7 依赖 V3+V4、V8 依赖 V3+V7、V9 依赖 V2+V3+V4），可在 V3/V4 就绪后并行（同批 ≤3）；V10 依赖 V3+V5+V6+V7+V8；V11 依赖 V5–V8+V10；V12 依赖 V11 并由 MV2 收口；V13 依赖 V9+V12；V14 依赖 V13；V15 依赖 V12（signoff 级交付包）；V16 依赖 V14+V15。
- 反馈边（不属于前置依赖，靠重跑与迭代实现，方案 §4.1）：V13 的覆盖洞回 V13 补进阶用例，或按归属回 V5（公共约束）/V7（驱动）/V8（模型适配）修平台；V14 的覆盖洞回 V14 补增强/定向用例，或按影响面回公共基线停点（改公共约束=回 V2/V5，改配置流程/比对节点=回 V3/V7）；回归失败按归属回对应停点；配置流程/比对节点定义错误回 V3 并重推下游。
- 基线与增量（方案 §10，scoped digest）：纯新增进阶/增强/定向用例只落在 `case_iterations/IT-*.yaml` 与 `testbench/{dut}/tc/it/`，不退 V1–V12、不使 MV1/MV2 失效；改公共约束/基础用例/配置流程仍按依赖级联退回。
- 交付包级别：handoff 闸门只在停点 1（plan）/12（rtl）/15（signoff）声明，其余停点不做交付包分档。

## 每个停点的动作

| 停点 | 角色 | 主要命令 | 产物 |
|------|------|----------|------|
| V1 | `v_plan` | `package <sys> check`、`gate --stop 1`、`review record --stop 1` | `vplan_doc/{sys}_input_review.md` |
| V2 | `v_plan` | `gate --stop 2`、`review record --stop 2`、`decision commit`（constraint_confirm） | `vplan_doc/{sys}_vplan.md`（功能/寄存器/接口清单 + AC/HC 约束清单） |
| V3 | `v_plan` | `gate --stop 3`、`review record --stop 3`、`trace --write` | `vplan_doc/{sys}_vspec.md`、`_case_plan.md`、`_case_catalog_base.yaml`、`_trace_matrix.md` |
| V4 | `v_env` | `tb-gen`、`run sim --compile-only`、`gate --stop 4` | `testbench/{dut}/` 骨架、`env_doc/{sys}_env_arch.md` |
| V5 | `v_rand` | `gate --stop 5`、`review record --stop 5` | `testbench/{dut}/rand/`、`vplan_doc/{sys}_rand_spec.md` |
| V6 | `v_ral` | RAL 生成、`gate --stop 6` | `regmodel/`、`env_doc/{sys}_ral_spec.md` |
| V7 | `v_env` | `gate --stop 7`、`review record --stop 7` | `env_doc/{sys}_agent_spec.md`、`testbench/{dut}/comp/` 驱动/monitor/sequence |
| V8 | `v_refm` | `golden register`、`gate --stop 8`（只接入既有模型，不编写/不校准） | `env_doc/{dut}_refm_spec.md`、`_scb_spec.md`、`{sys}_assert_spec.md`、`_refm_contract.md`、`comp/` scb/refm |
| V9 | `v_cov` | `gate --stop 9`、`review record --stop 9` | `cov_doc/`（cov_map 三类仓）、`testbench/{dut}/cov/` |
| V10 | `v_env` | `gate --stop 10`、`run sim --dry-run` | `testbench/{dut}/tc/`（基础 test/sequence/tc_list） |
| V11 | `v_regress` | `run selftest --sys <sys>`、`gate --stop 11` | `evidence/{sys}_tb_selftest.md`、`debug_doc/{sys}_tb_debug_map.md` |
| V12 | `v_regress` | `run smoke --sys <sys>`、`gate --stop 12`、`milestone confirm --id MV2` | `evidence/{sys}_smoke_report.md`（MV2 收口：全基础 CASE×seed） |
| V13 | `v_regress` | `iteration open/record/close`、`run sim --iteration IT-xxx`、`run coverage --iteration IT-xxx`、`gate --stop 13` | `case_iterations/IT-*.yaml`、`tc/it/`、`evidence/{sys}_regress_report.md`、`_cov_report.md`（collect） |
| V14 | `v_cov` | `run coverage --final`（绑定最终回归）、`gate --stop 14` | `evidence/{sys}_cov_report.md`（final：三类仓逐 bin 准出） |
| V15 | `v_gls` | `run gls --sys <sys>`、`gate --stop 15` | `regress_doc/{sys}_gls_plan.md`、`evidence/{sys}_gls_report.md` |
| V16 | `v_signoff` | `gate --stop 16`、`review record --stop 16`、`milestone confirm --id MV3` | `signoff/{sys}_verif_signoff.md`、`milestone_notes/MV3.md`（MV3 收口） |

迭代闭环（V13/V14，每轮一个 IT）：`iteration open` → 补用例/局部约束 → `run sim --scenario sys --iteration IT-xxx`（当前 active 集）→ `run coverage --iteration IT-xxx`（累计合并）→ 归因/补例/豁免 → `iteration close`。V13 完成前需项目裁决入库 `thresholds.advanced_plateau_rounds`（连续 N 轮无新增有效命中）；签核拒绝开放迭代。

## 命令速查

```text
# 状态与流转
python3 script/framework.py status <sys> [--brief]
python3 script/framework.py tick <sys>
python3 script/framework.py advance <sys> --stop N --to 进行中
python3 script/framework.py gate <sys> --stop N
python3 script/framework.py trace <sys> --write  # 原子重生成追溯矩阵，生成后勿手改
python3 script/framework.py hosts

# 迭代（方案 §9）
python3 script/framework.py iteration <sys> open --tier advanced --trigger 覆盖洞 --cases "CASE-X-101"
python3 script/framework.py iteration <sys> record --id IT-001 --regression R001 --coverage R002 --gaps "…归因"
python3 script/framework.py iteration <sys> close --id IT-001 --evidence "…闭合证据"
python3 script/framework.py iteration <sys> list

# 交付包
python3 script/framework.py package <sys> check
python3 script/framework.py package <sys> show --package <包目录>
python3 script/framework.py package <sys> import --package <包目录> [--scope module --dut <dut>]

# 裁决 / 问题 / 事项
python3 script/framework.py problem <sys> add --kind 待裁决 --options "A|B" --stop N --text "..."
python3 script/framework.py problem <sys> defer --id I00x --until <停点号|MV1|MV2|MV3> --reason "..."
python3 script/framework.py decision <sys> commit --from I00x --pick A --kind 方向
python3 script/framework.py decision <sys> commit --kind 记录 --content "..." --stop N
python3 script/framework.py item <sys> open --kind 调试 --side <side> --text "..."
python3 script/framework.py item <sys> set --id M0xx --text "..." --evidence <R号|路径>
python3 script/framework.py item <sys> end --id M0xx [--level L0..L3] [--sync "<回修章>"] [--decision <D号>]
python3 script/framework.py waive <sys> add --rule COV --where <位置> --decision <D号>

# 运行与调试
python3 script/framework.py run sim --sys <sys> [--scenario sys] [--seeds N] [--iteration IT-xxx] [--final] [--detach]
python3 script/framework.py run selftest --sys <sys> [--detach]
python3 script/framework.py run smoke --sys <sys>
python3 script/framework.py run coverage --sys <sys> [--iteration IT-xxx] [--final] [--detach]
python3 script/framework.py run gls --sys <sys> [--detach]
python3 script/framework.py run jobs [--sys <sys>]
python3 script/framework.py run wait --job <作业号>
python3 script/framework.py dbg <sys> signals|waves|wave|extract|npi trace ...
python3 script/framework.py fx tol '<W,I,t>'

# 审查 / 里程碑 / 小结
python3 script/framework.py review <sys> record --stop N --author <派工号> --reviewer <派工号> --report report/<文件>.md
python3 script/framework.py review <sys> archive --stop N --report report/<文件>.md --reason "处置结论"
python3 script/framework.py milestone <sys> show --id MV1|MV2|MV3
python3 script/framework.py milestone <sys> confirm --id MV1|MV2 --pick 通过
python3 script/framework.py milestone <sys> confirm --id MV3 --confirm "确认 <sys> 验证签核放行（MV3）通过"
python3 script/framework.py summary <sys> add --text "..."
```

命令面以 `python3 script/framework.py --help` 为准；C 模型不设独立命令（本框架只接入既有模型，不编写/不校准）；规则只写判据不写厂商参数。

## 每轮收尾

1. `tick <sys>`，按"智能体下一步可做的工作 / 等待开发者的事项"两张清单行动；开放迭代会在清单里给出下一轮闭环步骤。
2. 更新 `summary add` 与 `handoff set`（恢复入口）；停点完成或里程碑通过后的 git 快照由主持者自动提交。
3. 检查在途调试事项、未关闭阻断、待裁决问题是否都需要报开发者（出现即报、不攒批）。
