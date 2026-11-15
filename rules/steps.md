# 各停点写什么、审什么

> **生成物，请勿手改**：本文由 `python3 script/framework.py hosts` 从 `framework/hosts/steps.md` 与 `framework/flow_model.yaml` 渲染。要改内容请编辑 `framework/hosts/steps.md`，再重跑该命令。

> 作者：vick · 邮箱：ykun@yk9811.com

本文是十六个停点的执行索引：每个停点写哪份产物、正文含哪些章节、独立审查看什么。
章节名一律来自 `framework/templates/chapters.yaml`（下称"章节模型"），本文不再自造章节名；
各章节的列定义与写法细则在 `rules/templates/`，模板与章节模型一一对应。
产物正文从第 2 节起。数值、定点、容差只粘贴 `script/framework.py fx` 的输出。

停点总表（唯一事实源：`framework/flow_model.yaml` 的 `stops:`、`actions:` 与 `milestones:`；行、角色、闸门、完成方式、审查要求、所属里程碑都由它生成）：

| 行 | 名字 | 角色 | 闸门 | 完成方式 | 审查要求 | 所属里程碑 |
|----|------|------|------|----------|----------|--------------|
| 1 | 验证输入与功能点拆解 | `v_plan` | handoff、docs、vplan | 自动完成（`tick`） | `vspec_review`（计划/规格停点级） | MV1 |
| 2 | 验证方案与环境架构 | `v_plan` | docs、vspec | 自动完成（`tick`） | `vspec_review`（计划/规格停点级） | MV1 |
| 3 | 用例规划与追溯矩阵 | `v_plan` | docs、vplan、trace | 自动完成（`tick`） | `vspec_review`（计划/规格停点级） | MV1 |
| 4 | 平台骨架与 IO 接口/连线 | `v_env` | tbstruct | 自动完成（`tick`） | `tb_review`（平台停点级） | MV2 |
| 5 | 随机约束输入与确认 | `v_rand` | docs、rand | 自动完成（`tick`） | `vspec_review`（计划/规格停点级） | MV2 |
| 6 | 随机约束实现 | `v_rand` | rand | 自动完成（`tick`） | `tb_review`（平台停点级） | MV2 |
| 7 | 组件实现与参考/比对/断言接入 | `v_refm` | refm、golden | 自动完成（`tick`） | `tb_review`（平台停点级） | MV2 |
| 8 | 寄存器模型生成与嵌入 | `v_ral` | ral | 自动完成（`tick`） | `tb_review`（平台停点级） | MV2 |
| 9 | 覆盖率计划与模型 | `v_cov` | docs、covplan | 自动完成（`tick`） | `vspec_review`（计划/规格停点级） | MV2 |
| 10 | 用例编写 | `v_env` | tc | 自动完成（`tick`） | `tb_review`（平台停点级） | MV2 |
| 11 | 平台自测（pre-RTL） | `v_regress` | selftest、debugmap | 里程碑 MV2 收口；在途调试事项挡送审 | `tb_review`（平台停点级） | MV2 |
| 12 | 冒烟与平台准入 | `v_regress` | handoff、smoke、sim | 自动完成（`tick`）；在途调试事项挡送审 | 无（闸门与运行记录即审查） | MV3 |
| 13 | 回归与缺陷闭环（长随机 + 用例记录） | `v_regress` | regress、sim | 自动完成（`tick`）；在途调试事项挡送审 | 无（闸门与运行记录即审查） | MV3 |
| 14 | 覆盖率收集与增强 | `v_cov` | coverage | 自动完成（`tick`）；在途调试事项挡送审 | 无（闸门与运行记录即审查） | MV3 |
| 15 | 网表仿真（GLS） | `v_gls` | handoff、gatelevel | 自动完成（`tick`）；在途调试事项挡送审 | 无（闸门与运行记录即审查） | MV3 |
| 16 | 验证签核 | `v_signoff` | signoff | 里程碑 MV3 收口；在途调试事项挡送审 | `signoff_review`（签核级） | MV3 |


停点总表由 `python3 script/framework.py hosts` 从 `framework/flow_model.yaml` 生成，本文不复述完成方式；开发者审阅集中到里程碑。
各停点的"审查要点"供对应审查角色（见停点总表的"审查要求"列）与主持者核对审阅包用；不是逐停点问开发者。
已完成停点的产物改了，跑 `tick` 会把它自动退回进行中并按依赖级联下游；`gate` 仍按指纹不一致阻断。

## 行 1 验证输入与功能点拆解

执行角色：`v_plan`。模板：`rules/templates/vplan.md`。
输入：交付包 `input/handoff/<pkg>/docs/` 与 `extracts/`（info/flow/plan/spec/module_spec）；导入说明 `input/{sys}_input.md`（docs 闸门检查）。
必写：验证范围与不验证范围、功能点清单、风险与验证引擎、输入追溯。
功能点编号 `VP-<MOD>-NNN`；来源写交付包章节/输入编号 A001…/裁决号；每条功能点至少一种通过准则（scb/sva/golden/c_model）。
闸门：`handoff`（包完整、级别匹配）、`docs`（章节/占位/列序）、`vplan`（VP1–VP4、TR1 强约束追溯）。
审查要点：范围外是否显式列出；强约束输入是否全追溯；通过准则是否能落到 checker；功能点是否有遗漏或重复。

## 行 2 验证方案与环境架构

执行角色：`v_plan`。模板：`rules/templates/env_arch.md`。
必写：DUT 顶层与层次、环境划分、接口与连接、配置与寄存器、通过准则、时钟复位与超时、覆盖率目标、回归与签核准则。
闸门：`docs`、`vspec`（VA1–VA5）。
审查要点：DUT 端口与交付包 extracts 是否一致；env/agent 数量与主被动是否合理；通过准则是否落到具体 check 名；配置轴是否对应寄存器/参数。

## 行 3 用例规划与追溯矩阵

执行角色：`v_plan`。模板：`rules/templates/case_plan.md`。
必写：用例编号规则、用例规划、边界与异常、追溯矩阵。
用例规划表列见章节模型；一测试点一用例；随机用例引用已登记约束 ID；边界/异常每功能点至少一条或豁免。
闸门：`docs`、`vplan`（VC1–VC5、TR2）、`trace`。
审查要点：功能点是否全有用例；判据类型是否合法；配置组合与种子策略；追溯矩阵是否不断链。

## 行 4 平台骨架与 IO 接口/连线

执行角色：`v_env`。模板：`rules/templates/env_arch.md` §接口与连接。
必写：`testbench/{dut}/` 的 if/pkg/sim_top/agent/env/scb/refm 空壳、`tb.f`、cov 骨架、tests 骨架；生成物头部标"生成物，请勿手改"。
闸门：`tbstruct`（VG0/VGF、C0/C1、compile-only）。
审查要点：文件清单/命名；接口与 DUT 端口一致；时钟复位与超时用公共层；virtual interface 与 config_db 路径；可移植性。

## 行 5 随机约束输入与确认

执行角色：`v_rand`。模板：`rules/templates/rand_input.md`。
必写：随机化对象、配置参数、约束清单、非法组合、分布与权重、种子策略、待确认与裁决。
确认表每行要有 D 号或 `problem defer`；确认动作走 `constraint_confirm` 点选入库。
闸门：`docs`、`rand`（VR0/VR6/VR7）。
审查要点：约束与规格/裁决逐条一致；非法组合；分布合理性；可解性；是否把风险藏进未确认项。

## 行 6 随机约束实现

执行角色：`v_rand`。模板：`rules/templates/rand_spec.md`。
必写：实现结构、对账表、随机化调用点、偏置与权重、非法组合、种子与复现、变更记录；代码 `testbench/{dut}/rand/`。
闸门：`rand`（VR1–VR5）。
审查要点：R-ID 与代码锚点双向一致；`randomize()` 返回值检查；seed 只经运行参数；对账表可独立读懂。

## 行 7 组件实现与参考/比对/断言接入

执行角色：`v_refm`。模板：`rules/templates/refm_spec.md`、`scb_spec.md`、`assert_spec.md`、`refm_contract.md`。
必写：refm/scb/assert/契约四份规格 + `testbench/{dut}/comp/` + `model/` + `model_manifest.json` + golden 登记。
闸门：`refm`（VG1–VG7）、`golden`。
审查要点：refm 独立性；oracle 矩阵覆盖每个功能点；C 模型摘要/校准；scb 三条件；断言 disable/cover；容差用 `fx tol`。

## 行 8 寄存器模型生成与嵌入

执行角色：`v_ral`。模板：`rules/templates/ral_spec.md`。
必写：地址映射与寄存器清单、位域与属性、复位值与后门路径、前门/后门策略、predictor/adapter、寄存器覆盖、生成物与来源；`regmodel/`。
闸门：`ral`（RAL1–RAL5）。
审查要点：地址/位域/属性/复位值与交付包 `extracts/registers.json` 一致；后门路径；未映射地址报错；生成物登记。

## 行 9 覆盖率计划与模型

执行角色：`v_cov`。模板：`rules/templates/cov_plan.md`。
必写：覆盖目标、功能点与 bin 映射、covergroup 清单、代码覆盖与合并、收集命令、豁免、与回归联动；`cov_map.yaml`、`testbench/{dut}/cov/`。
闸门：`docs`、`covplan`（CP1–CP4）。
审查要点：功能点是否都有 bin；覆盖模型是否测设计级场景；交叉是否合理；目标可达成；bin 是否可空过。

## 行 10 用例编写

执行角色：`v_env`。模板：`rules/templates/case_plan.md` 与 `rules/tb.md`。
必写：`testbench/{dut}/tc/` 的 UVM test、sequence、`tc_list.svh`、`.f`；CASE-ID/testpoint 锚点；骨架标记清零。
闸门：`tc`（TC1–TC5 + T0–T6）。
审查要点：用例规划每行有 test；激励覆盖正常/边界/异常；期望与规格一致；随机 test seed 只经运行参数；用例真在检查而不是只跑通。

## 行 11 平台自测（pre-RTL）

执行角色：`v_regress`。模板：`rules/templates/selftest.md` 与 `rules/templates/tb_debug_map.md`。
必写：`evidence/{sys}_tb_selftest.md` 的 ST-01…ST-09；`debug_doc/{sys}_tb_debug_map.md` 全表；stub、注错、确定性、交叉核对。
闸门：`selftest`（ST1–ST6）、`debugmap`（DM1–DM6）。
审查要点：每类 checker 是否被注错覆盖；是否把期望改成实际绕开；同 seed 确定性；调试地图是否覆盖全部组件/checker/test；平台代码改了地图是否同步。

## 行 12 冒烟与平台准入

执行角色：`v_regress`。模板：`rules/templates/smoke.md`。
必写：冒烟子集、结果、失败/调试事项、准入结论；运行记录。
闸门：`handoff`（rtl 级）、`smoke`（SM1–SM4）、`sim`（冒烟子集全 PASS）。
审查要点：无骨架/占位；无在途调试事项；平台自测报告未过期；冒烟子集与用例规划一致。

## 行 13 回归与缺陷闭环（长随机 + 用例记录）

执行角色：`v_regress`。模板：`rules/templates/regress_plan.md`、`regress_report.md`。
必写：分层与触发、种子策略、波形/日志策略、并行与算力、失败分诊与用例记录、归档种子、报告与升级；`cases/`。
闸门：`regress`（REG1–REG5）、`sim`（全量用例×seed）。
审查要点：全量 `cases_run` 与 tc_all×seed；失败有 case record 与 replay；冻结 RTL 绑定；长随机参数登记；归档种子进入回归清单。

## 行 14 覆盖率收集与增强

执行角色：`v_cov`。模板：`rules/templates/cov_report.md`。
必写：数据来源与合并、功能覆盖、代码覆盖、未覆盖归因、补用例/补约束、豁免、结论；新增用例回行 10。
闸门：`coverage`（CC1–CC4 + COV）。
审查要点：覆盖率记录绑定最近全量回归；功能覆盖闭合或逐 bin 归因；下调阈值有 D 号；补用例是否真覆盖缺口。

## 行 15 网表仿真（GLS）

执行角色：`v_gls`。模板：`rules/templates/gls_plan.md`、`gls_report.md`。
必写：目标与范围、网表/SDF 来源、零延迟/SDF 两档、X/DFT、存储模型、通过准则、豁免；运行记录。
闸门：`handoff`（signoff 级）、`gatelevel`（GLS1–GLS6）。
审查要点：零延迟必过；SDF 子集必过或有 D 号；时序违例单列；TB/golden 版本与 RTL 回归一致；X/notifier 汇总；DFT 旁路。

## 行 16 验证签核

执行角色：`v_signoff`。模板：`rules/templates/signoff.md`。
必写：范围与版本、计划闭合、覆盖率、回归、断言、缺陷与豁免、GLS、工具与可复现、残余风险、结论；签核记录由引擎渲染。
闸门：`signoff`（SIGN1–SIGN7）。MV3 终端照抄。
审查要点：冻结五元组齐备；计划闭合率；豁免正当性；残余风险是否说清；不采信自报数字。

## 审查共通

先查后问：任何待点选项提报前，先查交付包、上游产物、已入库裁决与本框架规则，确无答案才提报，并附查证范围。
呈现待点选项出现即报、不攒批，并给出"推迟决定"一项，裁完再改；改动处带 `〔Dx-xxx〕` 注记。
控制文档只记进度与裁决，产物只写验证内容，口径见 `rules/documents.md`。
