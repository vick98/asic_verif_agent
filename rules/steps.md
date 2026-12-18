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
| 1 | 验证输入包验收与输入追溯 | `v_plan` | handoff、docs | 自动完成（`tick`） | `vspec_review`（计划/规格停点级） | MV1 |
| 2 | VPLAN：功能、清单与约束 | `v_plan` | docs、vplan | 自动完成（`tick`） | `vspec_review`（计划/规格停点级） | MV1 |
| 3 | VSPEC：配置流程、比对节点与用例基线 | `v_plan` | docs、vplan、vspec、trace | 自动完成（`tick`） | `vspec_review`（计划/规格停点级） | MV1 |
| 4 | UVM 环境架构与平台骨架 | `v_env` | tbstruct、vspec | 自动完成（`tick`） | `tb_review`（平台停点级） | MV2 |
| 5 | 公共随机约束实现 | `v_rand` | rand | 自动完成（`tick`） | `tb_review`（平台停点级） | MV2 |
| 6 | 寄存器模型生成与嵌入 | `v_ral` | ral | 自动完成（`tick`） | `tb_review`（平台停点级） | MV2 |
| 7 | 配置驱动与 UVM 组件实现 | `v_env` | docs、vspec | 自动完成（`tick`） | `tb_review`（平台停点级） | MV2 |
| 8 | 既有参考模型接入与比对/断言实现 | `v_refm` | refm、golden | 自动完成（`tick`） | `tb_review`（平台停点级） | MV2 |
| 9 | 覆盖率计划与基线模型 | `v_cov` | docs、covplan | 自动完成（`tick`） | `vspec_review`（计划/规格停点级） | MV2 |
| 10 | 公共 sequence/test 库与基础用例实现 | `v_env` | tc | 自动完成（`tick`） | `tb_review`（平台停点级） | MV2 |
| 11 | 平台自测（pre-RTL） | `v_regress` | selftest、debugmap | 自动完成（`tick`）；在途调试事项挡送审 | `tb_review`（平台停点级） | MV2 |
| 12 | 全部基础用例冒烟与平台准入 | `v_regress` | handoff、smoke、sim | 里程碑 MV2 收口；在途调试事项挡送审 | 无（闸门与运行记录即审查） | MV2 |
| 13 | 进阶用例迭代与覆盖分析 | `v_regress` | regress、sim、coverage | 自动完成（`tick`）；在途调试事项挡送审 | 无（闸门与运行记录即审查） | MV3 |
| 14 | 增强/定向用例迭代与覆盖率准出 | `v_cov` | coverage | 自动完成（`tick`）；在途调试事项挡送审 | 无（闸门与运行记录即审查） | MV3 |
| 15 | 网表仿真（GLS） | `v_gls` | handoff、gatelevel | 自动完成（`tick`）；在途调试事项挡送审 | 无（闸门与运行记录即审查） | MV3 |
| 16 | 最终准出与验证签核 | `v_signoff` | signoff | 里程碑 MV3 收口；在途调试事项挡送审 | `signoff_review`（签核级） | MV3 |


停点总表由 `python3 script/framework.py hosts` 从 `framework/flow_model.yaml` 生成，本文不复述完成方式；开发者审阅集中到里程碑。
各停点的"审查要点"供对应审查角色（见停点总表的"审查要求"列）与主持者核对审阅包用；不是逐停点问开发者。
已完成停点的产物改了，跑 `tick` 会把它自动退回进行中并按依赖级联下游；`gate` 仍按指纹不一致阻断。
基线与增量（scoped digest）：纯新增进阶/增强/定向用例落在 `case_iterations/IT-*.yaml` 与 `testbench/{dut}/tc/it/`，不退基线停点；改公共约束/基础用例/配置流程仍级联退回（见 `rules/workflow.md`）。

## 行 1 验证输入包验收与输入追溯

执行角色：`v_plan`。模板：`rules/templates/input_review.md`。
输入：交付包 `input/handoff/<pkg>/docs/` 与 `extracts/`。六类输入（算法文档/寄存器资料/接口资料/子系统流程/方案/详设）齐备或明确缺失：缺的类在交付包 `MANIFEST.yaml` 的 `known_gaps` 按组名登记（`HD3`），并写明影响与补交口径；寄存器/接口可由 extracts 结构化来源替代。
闸门：`handoff`（包完整、六类输入组、级别匹配）、`docs`（章节/占位/列序）。
审查要点：六类输入是否逐类核对；缺失是否显式登记且写了影响面；可信度分级与冲突未决项；输入追溯映射口径。

## 行 2 VPLAN：功能、清单与约束

执行角色：`v_plan`。模板：`rules/templates/vplan.md`。
必写：验证范围与不验证范围、功能点清单（VP-ID）、寄存器清单、接口清单、**算法约束清单（AC-ID + 公共 R-ID）**、**硬件约束清单（HC-ID）**、风险与验证引擎、输入追溯。
约束前移（方案 §6.2）：公共合法域/交叉约束/非法组合在 VPLAN 定义（`VP6`/`VP7`），随机约束确认走 `constraint_confirm` 点选入库（`VR7`，无确认记录不得送审）。
闸门：`docs`、`vplan`（VP1–VP5、VP6/VP7、VR7、TR1）。
审查要点：约束清单是否完整且每行带 R-ID；寄存器/接口清单与交付包 extracts 逐名对账（`VP2`）；范围外是否显式列出；强约束输入是否全追溯。

## 行 3 VSPEC：配置流程、比对节点与用例基线

执行角色：`v_plan`。模板：`rules/templates/vspec.md`、`case_plan.md`。
必写：`vplan_doc/{sys}_vspec.md` 的配置流程（CFG-ID）、DUT 工作与驱动流程（FLOW-ID）、比对节点（CHECK-ID）三类规格；`_case_plan.md` 用例规划与动态参数矩阵；`_case_catalog_base.yaml` 基础用例目录（层级 basic/advanced/enhanced/directed 与激励方式分开写）；`_trace_matrix.md`（生成物）。
基础基线（方案 §7）：V3 只强制 basic 层级完整——每个功能点至少一条基础用例（`VC1`）；进阶/增强/定向允许只登记 backlog，不阻断。
闸门：`docs`、`vplan`（VC1 按 basic、VC2–VC4 行校验、VC7 CSR）、`vspec`（VS1 三表、VS3 引用闭合：CFG→HC、FLOW→CFG/HC、CHECK→VP、case→CHECK）、`trace`（TR2）。
审查要点：基础用例集是否覆盖全部功能点；CFG/FLOW/CHECK 引用是否闭合（不查平台代码）；backlog 是否有下一步；追溯缺口有断点说明。

## 行 4 UVM 环境架构与平台骨架

执行角色：`v_env`。模板：`rules/templates/env_arch.md`。
必写：环境架构（DUT 顶层与层次、环境划分、接口与连接、配置与寄存器、通过准则、时钟复位与超时、覆盖率目标、回归与签核准则）+ `testbench/{dut}/` 的 if/pkg/sim_top/agent/env/scb/refm 空壳、`tb.f`、cov 骨架、tests 骨架；生成物头部标"生成物，请勿手改"。
闸门：`tbstruct`（VG0/VGF、C0/C1）、`vspec`（VA1–VA5：端口表 vs extracts、环境划分、通过准则、配置轴、DUT 顶层）。
审查要点：文件清单/命名；接口与 DUT 端口一致；时钟复位与超时用公共层；virtual interface 与 config_db 路径；环境划分与 V3 的 CFG/FLOW 对应。

## 行 5 公共随机约束实现

执行角色：`v_rand`。模板：`rules/templates/rand_spec.md`。
必写：实现结构、对账表、随机化调用点、偏置与权重、非法组合、种子与复现、变更记录；代码 `testbench/{dut}/rand/`。
公共约束直接对账 VPLAN（方案 §6.2/§8.1）：rand_spec 与代码里的每个 R-ID 都必须在行 2 的 AC/HC 清单登记（双向，`VR2`）；用例层只允许追加/收窄，不得绕过公共合法域。
闸门：`rand`（VR1–VR5 + VPLAN 双向对账）。
审查要点：R-ID 与代码锚点、VPLAN 三方一致；`randomize()` 返回值检查；seed 只经运行参数；对账表可独立读懂。

## 行 6 寄存器模型生成与嵌入

执行角色：`v_ral`。模板：`rules/templates/ral_spec.md`。
必写：地址映射与寄存器清单、位域与属性、复位值与后门路径、前门/后门策略、predictor/adapter、寄存器覆盖、生成物与来源；`regmodel/`。
闸门：`ral`（RAL1–RAL5）。
审查要点：地址/位域/属性/复位值与交付包 `extracts/registers.json`（即 VPLAN 寄存器清单的机器源）一致；后门路径；未映射地址报错；生成物登记。

## 行 7 配置驱动与 UVM 组件实现

执行角色：`v_env`。模板：`rules/templates/agent_spec.md`。
必写：agent_spec（职责与边界、接口与时钟域、事务与序列、驱动时序、监视采样点、配置参数、错误注入、覆盖点、组件连接）+ `testbench/{dut}/comp/` 的 driver/monitor/sequencer/配置 sequence。
按 V3 的 CFG/FLOW 实现（方案 §8.2）：每个 CFG-ID/FLOW-ID 在 agent_spec 与平台代码里要有实现锚点（`VS4`）；门控顺序、复位时点、寄存器写入时序、状态等待、比对窗口都来自 VSPEC。
闸门：`docs`、`vspec`（VA1–VA5 环境架构复核 + VS4 实现锚点）。
审查要点：CFG/FLOW 是否逐条有锚点；驱动时序与 VSPEC 一致；randomize 调用点登记；组件归属清晰。

## 行 8 既有参考模型接入与比对/断言实现

执行角色：`v_refm`。模板：`rules/templates/refm_spec.md`、`scb_spec.md`、`assert_spec.md`、`refm_contract.md`。
必写：refm/scb/assert/契约四份规格 + `testbench/{dut}/comp/` 的 scoreboard/refm adapter/SVA + `model/`（外部交付的 C 模型 + `model_manifest.json`）+ golden 登记。
接入边界（方案 §8.3）：**只接入既有 C/SV 模型，不编写、不校准模型算法**；`model_manifest.json` 的 digest/version/api 缺一即 `VG3` 阻断；校准材料只作外部交付信息登记。VSPEC 的每个 CHECK-ID 要有 spec/代码落点（`VG8`）。
闸门：`refm`（VG1–VG8）、`golden`。
审查要点：refm 独立性；oracle 矩阵覆盖每个功能点；C 模型 manifest 三要素齐；scb 三条件；断言 disable/cover；容差用 `fx tol`；CHECK-ID 落点。

## 行 9 覆盖率计划与基线模型

执行角色：`v_cov`。模板：`rules/templates/cov_plan.md`。
必写：覆盖目标、功能点与 bin 映射、covergroup 清单、代码覆盖与合并、收集命令、豁免、与回归联动；`cov_doc/cov_map.yaml` 三类仓（features/parameters/crosses，条目带稳定 cov_id）、`testbench/{dut}/cov/`。
闸门：`docs`、`covplan`（CP1–CP5：功能点 bin 映射、TB_COV_EN 隔离、目标裁决、bin 名一致、cov_id 与 case catalog 对账）。
审查要点：功能点是否都有 bin；三类仓是否齐全且带 cov_id；覆盖模型是否测设计级场景；交叉是否合理；bin 是否可空过。

## 行 10 公共 sequence/test 库与基础用例实现

执行角色：`v_env`。模板：`rules/templates/case_plan.md` 与 `rules/tb.md`。
必写：`testbench/{dut}/tc/` 的 UVM test、公共 sequence、基础 `tc_list.svh`、`.f`；CASE-ID/testpoint 锚点；骨架标记清零。只强制**基础用例**实现（`VC1` 按 basic 对账）——backlog 用例不阻断；迭代实现进 `tc/it/`（V13/V14 核）。
闸门：`tc`（TC1–TC5 + T0–T6，对账范围=basic）。
审查要点：基础用例目录每行有 test；激励覆盖正常/边界/异常；期望与规格一致；随机 test seed 只经运行参数；用例真在检查而不是只跑通。

## 行 11 平台自测（pre-RTL）

执行角色：`v_regress`。模板：`rules/templates/selftest.md` 与 `rules/templates/tb_debug_map.md`。
必写：`evidence/{sys}_tb_selftest.md` 的 ST-01…ST-09；`debug_doc/{sys}_tb_debug_map.md` 全表；stub、注错、确定性、交叉核对（含 C 模型 wrapper 加载/比对 sanity，不要求校准记录）。
闸门：`selftest`（ST1–ST6）、`debugmap`（DM1–DM6）。
审查要点：每类 checker 是否被注错覆盖；是否把期望改成实际绕开；同 seed 确定性；调试地图是否覆盖全部组件/checker/test；平台代码改了地图是否同步。

## 行 12 全部基础用例冒烟与平台准入

执行角色：`v_regress`。模板：`rules/templates/smoke.md`。
必写：基础用例集（= case catalog basic 全集）、结果、失败/调试事项、准入结论；运行记录。
冒烟集严格等于全部基础用例（方案 §4 V12）：基础 CASE×seed 全 PASS、无缺跑、无替代（`SM5`）；基础用例文件集摘要（scope.case_set）与当前一致。
闸门：`handoff`（rtl 级）、`smoke`（SM1–SM5）、`sim`（basic_smoke 全量口径）。
审查要点：无骨架/占位；无在途调试事项；平台自测报告未过期；冒烟集与基础用例目录精确一致。本停点是 **MV2 的收口**：全基础冒烟通过后平台冻结。

## 行 13 进阶用例迭代与覆盖分析

执行角色：`v_regress`。模板：`rules/templates/regress_plan.md`、`regress_report.md`、`cov_report.md`。
必写：每轮迭代一个 IT（`iteration open/record/close`）：新增/修改 CASE（`case_iterations/IT-*.yaml`、`tc/it/`）、当前 active 集回归（`run sim --iteration IT-xxx`）、累计合并覆盖率（`run coverage --iteration IT-xxx`，collect 口径）、未覆盖归因与下一步。
闸门：`regress`（REG1–REG5）、`sim`（iteration 模式：case_set 漂移/迭代绑定）、`coverage`（collect：真实/绑定/归因，不比最终阈值）。
瓶颈判据（方案 §9.4）：`thresholds.advanced_plateau_rounds` 项目化配置（连续 N 轮无新增有效命中），未配置 V13 保持进行中并点名需项目裁决；开放迭代（含 enhanced/directed）必须在 V13 收口前闭合。
审查要点：每轮 IT 证据闭环（回归/覆盖率 R 号、归因、闭合证据）；旧全量在新增 active 用例后是否重跑；瓶颈判据有裁决。

## 行 14 增强/定向用例迭代与覆盖率准出

执行角色：`v_cov`。模板：`rules/templates/cov_report.md`。
必写：增强/定向补例迭代 + 最终覆盖率准出：`run coverage --final`（绑定最终全量回归）；三类覆盖仓（功能/参数/交叉）逐 bin 闭合或有效豁免（`CC6`）；代码覆盖达阈值；无开放迭代（`CC4`）。
闸门：`coverage`（final：CC1–CC6 + COV）。
审查要点：最终收集带 final 且绑定最终回归；逐 bin 命中或豁免（不能拿聚合 func 绕过）；补用例是否真覆盖缺口；下调阈值有 D 号。

## 行 15 网表仿真（GLS）

执行角色：`v_gls`。模板：`rules/templates/gls_plan.md`、`gls_report.md`。
必写：目标与范围、网表/SDF 来源、零延迟/SDF 两档、X/DFT、存储模型、通过准则、豁免；运行记录。
闸门：`handoff`（signoff 级）、`gatelevel`（GLS1–GLS6）。
审查要点：零延迟必过；SDF 子集必过或有 D 号；时序违例单列；TB/golden 版本与 RTL 回归一致；X/notifier 汇总；DFT 旁路。

## 行 16 最终准出与验证签核

执行角色：`v_signoff`。模板：`rules/templates/signoff.md`。
必写：范围与版本、计划闭合、覆盖率、回归、断言、缺陷与豁免、GLS、工具与可复现、残余风险、结论；签核记录由引擎渲染。
签核只接受（方案 §11.3）：无开放迭代；全部 active 用例纳入最终回归（final + case_set 一致）；最终回归全 PASS；三类仓闭合或有效豁免；最终 coverage 绑定最终回归；GLS、缺陷、豁免、冻结版本证据新鲜。
闸门：`signoff`（SIGN1–SIGN7 + 最终准出）。MV3 终端照抄。
审查要点：冻结五元组齐备；计划闭合率；开放迭代为零；豁免正当性；残余风险是否说清；不采信自报数字。

## 审查共通

先查后问：任何待点选项提报前，先查交付包、上游产物、已入库裁决与本框架规则，确无答案才提报，并附查证范围。
呈现待点选项出现即报、不攒批，并给出"推迟决定"一项，裁完再改；改动处带 `〔Dx-xxx〕` 注记。
控制文档只记进度与裁决，产物只写验证内容，口径见 `rules/documents.md`。
