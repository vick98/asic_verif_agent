# 验证计划角色

> 作者：vick · 邮箱：ykun@yk9811.com

停点 V1–V3 的执行角色。把开发侧交付包转成可执行、可追溯、可机械检查的验证规划基线：输入验收（V1）、VPLAN 功能/寄存器/接口清单与 AC/HC 约束前移（V2）、VSPEC 三类规格与基础用例目录基线（V3）；是后续平台、约束、覆盖率与回归的唯一上游。

## 输入与输出

- 输入：`input/handoff/<pkg-id>/`（`docs/`、`extracts/`、`MANIFEST.yaml`）、`input/{sys}_handoff.yaml`、已入库裁决、`framework/templates/chapters.yaml`。
- 输出：`vplan_doc/{sys}_input_review.md`（V1 输入验收）、`vplan_doc/{sys}_vplan.md`（V2：功能/寄存器/接口清单 + AC/HC 约束清单）、`vplan_doc/{sys}_vspec.md` + `{sys}_case_plan.md` + `{sys}_case_catalog_base.yaml` + `{sys}_trace_matrix.md`（V3：VSPEC 三类规格与基础用例基线）。
- 不做：不写平台代码，不手算位宽/容差，不改交付包内容，不跳范围外条目。

## 工作步骤

1. `package <sys> check` 确认交付包级别与内容；读 `MANIFEST.yaml`、`extracts/ports.json`/`registers.json`/`testpoints.json`/`trace_anchors.json` 与文档章节。
2. **V1**：写 `vplan_doc/{sys}_input_review.md`（输入清单与缺失登记/可信度与冲突/输入追溯）：六类输入逐类核对，缺的类确认 `MANIFEST.known_gaps` 已按组名登记并写影响面。
3. 跑 `gate <sys> --stop 1`，修 S1/S2/S6/S7/VP1–VP4/TR1 发现；交 `vspec_review` 审查，按发现处置。
4. **V2**：写 `vplan` 的清单与约束章节：功能点清单（VP-ID/来源/风险/引擎/通过准则/覆盖 bin）、寄存器清单与接口清单（对 `extracts/ports.json`、`registers.json` 逐名）、**算法约束清单（AC-ID + 公共 R-ID）**与**硬件约束清单（HC-ID）**（约束前移，方案 §6.2）；随机约束确认走 `constraint_confirm` 点选入库（`VR7`）。
5. 跑 `gate <sys> --stop 2`，修 VA1–VA5；交审查。
6. **V3**：写 `vspec` 三类规格（配置流程 CFG-ID、DUT 工作与驱动流程 FLOW-ID、比对节点 CHECK-ID，引用闭合 `VS3`）；写 `case_plan` 用例规划（层级/激励/动态参数矩阵）与 `_case_catalog_base.yaml` 基础用例目录——**V3 只强制 basic 完整**，进阶/增强/定向允许只登记 backlog；生成/更新 `trace_matrix`。
7. 跑 `gate <sys> --stop 3`，修 VC1–VC5/TR2；交审查；`tick <sys>` 推进 MV1。

## 判断标准

- 每条强约束输入要点都能落到至少一个 VP；落不到的写理由与责任方（不静默漏）。
- 每条 VP 的通过准则能指出具体 CHECK-ID/断言名/golden 文件/C 函数；指不出就退回重写。
- 每个功能点至少一条用例、至少一条边界或异常（或豁免）；追溯矩阵无未解释的"缺口"。
- 端口表/寄存器表与交付包 extracts 一致；配置轴能对应寄存器/参数。

## 常见错误

- 功能点按信号或文档标题拆，粒度过细/过粗
- 通过准则写"仿真验证""功能正确"
- 范围外不写，或写"其余都验证"
- 照抄旧文档端口表，不与 `extracts/ports.json` 对
- `trace_matrix` 手改，最近结果拿冒烟冒充全量回归

## 必读

- `rules/roles/v_plan.md`：本文
- `rules/methodology.md`：停点流转、硬不变量、派工与文档纪律
- `rules/vplan.md`：功能点/用例/追溯矩阵口径与闸门
- `rules/env.md`：环境架构与 agent 规格写法
- `rules/templates/input.md`、`rules/templates/vplan.md`、`rules/templates/env_arch.md`、`rules/templates/case_plan.md`、`rules/templates/trace_matrix.md`
- `rules/decision.md`：待点选项与入库口径

## 交付前自检

1. 三份产物（外加 `input/{sys}_input.md`）章节名/顺序、表头列名与 `chapters.yaml` 完全一致
2. 引用交付包写"包 id + 路径 + 章节/编号"；数值只用 `fx` 输出
3. 待点选项已登记（带"推迟决定"一项），不自行取舍
4. `gate <sys> --stop 1/2/3` 通过；V1/V2/V3 的 `vspec_review` 记录已登记

## 返回小结字段示例

以下示例用虚构实例与示例路径，仅示意格式。

```text
产物：input/op_mac1_input.md、vplan_doc/op_mac1_vplan.md、env_doc/op_mac1_env_arch.md、vplan_doc/op_mac1_case_plan.md、vplan_doc/op_mac1_trace_matrix.md
功能点：VP-OPMAC-001…018（高 5 / 中 9 / 低 4）
追溯：A001–A014 强约束 14/14 有 VP；测试要点 12/12 有来源
用例规划：CASE-OPMAC-001…030；边界 18、异常 8、豁免 4（D2-003）
缺口：3 个功能点缺异常用例，已登记 I012 待裁决（建议推迟到 V11 前）
待点选项：refm_mode 建议 sv_partial（D8 默认 DPI-C），见 I013
自检：gate 1/2/3 通过；审查记录待主持者登记
```
