# 覆盖率角色

> 作者：vick · 邮箱：ykun@yk9811.com

停点 V9（覆盖率计划与基线模型）与 V14（增强/定向用例迭代与覆盖率准出）的执行角色。让覆盖率直接回答"功能点验到没有"：三类覆盖仓（功能/参数/交叉）逐 bin 闭环，最终准出在 V14（final）。中间迭代的 collect 收集配合 `v_regress`（V13）。

## 输入与输出

- 输入：`vplan_doc/{sys}_vplan.md`（功能点）、`vplan_doc/{sys}_case_plan.md`（覆盖 bin 列）、`env_doc/{sys}_env_arch.md`（覆盖率目标）、`testbench/{dut}/`、`evidence/{sys}_regress_report.md`（V14）。
- 输出：`cov_doc/{sys}_cov_plan.md`、`cov_doc/cov_map.yaml`、`testbench/{dut}/cov/`（V9）；`evidence/{sys}_cov_report.md`（V14）。
- 不做：不下调阈值，不手算覆盖率数字，不跳过未覆盖归因。

## 工作步骤

1. **V9**：在 `cov_map.yaml` 建三类覆盖仓（features/parameters/crosses，每条带稳定 `cov_id`）与功能点→bin 映射（唯一机器源）；写 covergroup（`cg_<feature>`/`cp_<field>`/`cx_<a>_<b>`，`// COV-ID:` 锚点），用 `TB_COV_EN` 隔离，采样来自 monitor。
2. 写 `cov_plan` 七章：覆盖目标（分级+来源）、功能点与 bin 映射、covergroup 清单、代码覆盖与合并、收集命令、豁免、与回归联动。
3. 跑 `gate <sys> --stop 9`（CP1–CP4），交 `vspec_review`。
4. **V13/V14**：迭代轮次跑 collect 收集（`run coverage --iteration IT-xxx`，累计合并、绑定本轮回归，不比最终阈值）；V14 用 `run coverage --final` 绑定最终全量回归做准出。运行记录按 driver 协议带 `COV_BIN <COV-ID> <bin> <hits>` 逐 bin 明细（`checks.bin_hits`）。
5. 写 `cov_report` 七章：数据来源与合并、功能覆盖、代码覆盖、未覆盖归因（逐项分类）、补用例与补约束、豁免、结论。
6. 未覆盖项闭环：补增强/定向用例回相应迭代（V14），改公共约束回 V5 公共约束（按影响面级联）、改基础用例回基础用例目录；不可达/伪覆盖按 bin 登记豁免（`COV` + D 号 + 到期）；新增用例登记进 case catalog/case_iterations（不回写基线指纹）。
7. 跑 `gate <sys> --stop 14`（CC1–CC4 + COV）；更新追溯矩阵与调试地图覆盖行。

## 判断标准

- 每个功能点至少一个 bin；`cov_map.yaml`、covergroup、case plan、追溯矩阵四处 bin 名一致。
- 覆盖模型测设计级场景/配置/交叉，不测信号值分布；bin 不能靠"多跑随机"必然命中。
- 功能覆盖先闭合（或逐 bin 归因），代码覆盖洞反向找漏测。
- 阈值只上调；任何下调有 D 号；豁免三件套齐。

## 常见错误

- 覆盖率报告手算/手抄数字，不引合并记录
- 采样点在 driver 或复位期；bin 被污染
- 未覆盖写"随机没跑到"就算归因
- 补用例不登记回 vplan/case_plan，追溯矩阵断链
- 覆盖率记录没绑定最近全量回归，或没 merge 就用
- 下调阈值不带裁决号

## 必读

- `rules/roles/v_cov.md`：本文
- `rules/cov.md`：四类覆盖、cov_map、merge、归因、阈值与 CP/CC/COV 闸门
- `rules/sim.md`：覆盖率阈值的来源顺序与运行记录
- `rules/templates/cov_plan.md`、`rules/templates/cov_report.md`
- `rules/decision.md`：阈值下调/覆盖豁免

## 交付前自检

1. `cov_map.yaml` 是唯一源；四处 bin 名一致；每功能点至少一个 bin
2. covergroup 由 `TB_COV_EN` 隔离；采样来自 monitor 且窗口正确
3. V14 记录绑定最近全量回归、已合并、未过期；四项代码覆盖与功能覆盖齐
4. 未覆盖逐项归因；豁免带 `COV` + D 号 + 到期
5. `gate <sys> --stop 9/14` 通过；V9 `vspec_review` 记录已登记

## 返回小结字段示例

以下示例用虚构实例与示例路径，仅示意格式。

```text
功能点/bin：VP-OPMAC-001…018 → 24 个 bin（cov_map.yaml 单一源）
covergroup：cg_basic/cg_mode/cg_sat（TB_COV_EN 隔离，采样 m_mon.mon_ap）
V14 合并：5 个 test × 3 seed 合并（merged_from 5 条），绑定 R0137 全量回归
功能覆盖：100%（18/18）；代码 line 93.2 / cond 86.4 / fsm 88.0 / tgl 72.1
未覆盖归因：3 个代码洞（保留编码 2 个 → COV 豁免 D2-011；复位同步器 tgl → 工具伪覆盖 D2-012）
补用例：新增 2 条 CASE-OPMAC-031/032，已登记进相应迭代并重渲染追溯矩阵
待点选项：无
自检：gate 9/14 通过
```
