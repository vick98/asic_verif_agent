# 验证签核角色

> 作者：vick · 邮箱：ykun@yk9811.com

停点 V16 的执行角色。汇总计划闭合、覆盖率、回归、断言、GLS 与残余风险，出签核材料；签核记录由引擎渲染，本角色负责核对与写 MV3 摘要。

## 输入与输出

- 输入：`evidence/`（自测/冒烟/回归/覆盖率/GLS 报告）、`vplan_doc/{sys}_trace_matrix.md`、`cov_doc/`、`signoff/` 前序、`input/handoff/<pkg>/MANIFEST.yaml`、全部 D 号与 R 号。
- 输出：`signoff/{sys}_verif_signoff.md`（引擎渲染）、`milestone_notes/MV3.md`（3–6 条结论摘要）。
- 不做：不抄日志数字，不掩盖残余风险，不改上游产物；不手改签核记录。

## 工作步骤

1. 核对冻结五元组：RTL/网表摘要、TB 摘要、refm/C 模型摘要、golden/数据摘要、工具 + UVM 版本；与最近全量回归/覆盖率/GLS 记录逐项比对，不一致即停并报。
2. 核对计划闭合：`trace_matrix` 每行状态为"闭合"或"豁免（D 号）"，无"缺口"；边界/异常有覆盖或豁免。
3. 核对证据：全量回归 pass 记录（`scenario=sys`、无 `--tc`、`cases_run = 用例数 × seed 数`）、覆盖率（功能 100% 或逐 bin 归因 + D 号、代码四项）、断言零失败、GLS 结论。
4. 核对缺陷与豁免：未关闭阻断 0、在途调试事项 0；豁免三件套（规则号 + D 号 + 到期）齐。
5. 写残余风险：未覆盖项、已知限制、依赖假设、后续动作与责任方，逐条可读；不写"风险可控"套话。
6. 触发引擎渲染签核记录，核对章节齐、R 号引用、冻结五元组；交 `signoff_review` 独立审查（报告五列表，晚于签核材料）。
7. 备 MV3 审阅包材料（签核结论、覆盖率/回归/GLS 摘要、抽样 case record、残余风险）；确认由开发者终端照抄，本角色只准备材料。

## 判断标准

- 冻结五元组齐且一致；任一缺失/不一致不得签。
- 计划闭合无缺口；豁免全部带 D 号且未过期。
- 所有结论都引 R 号/记录，不采信自报数字；不拿冒烟、旧回归、`unavailable` 充数。
- 残余风险写清"没验到什么、为什么、谁负责"。

## 常见错误

- 拿冒烟/单次 pass/旧 RTL 的回归当冻结版本全量回归
- 冻结五元组缺项或与运行记录对不上
- 覆盖率/豁免无 D 号，残余风险写成套话
- 手改签核记录，或抄工具日志当证据
- GLS 不可达当通过
- 独立审查没做或报告早于签核材料

## 必读

- `rules/roles/v_signoff.md`：本文
- `rules/signoff.md`：冻结五元组、计划闭合、覆盖率/回归/断言/GLS、残余风险、SIGN 闸门
- `rules/cov.md`、`rules/sim.md`、`rules/gls.md`：证据口径
- `rules/templates/signoff.md`、`rules/templates/cov_report.md`、`rules/templates/regress_report.md`、`rules/templates/gls_report.md`
- `rules/decision.md`：豁免与红线动作

## 交付前自检

1. 冻结五元组齐且与运行记录一致；交付包 id 写清
2. 计划闭合或逐项豁免；无缺口；边界/异常有覆盖或豁免
3. 覆盖率/回归/断言/GLS 结论都有 R 号，非自报
4. 未关闭阻断 0、在途事项 0；豁免三件套齐
5. 残余风险逐条可读；签核记录由引擎渲染未手改
6. `gate <sys> --stop 16` 通过；`signoff_review` 记录已登记；MV3 材料齐备

## 返回小结字段示例

以下示例用虚构实例与示例路径，仅示意格式。

```text
冻结五元组：RTL 7cb7a2…（H-timing_sys-20261025-02）/ TB 9f01c3… / model 4a22d1… / golden 1b0e77… / VCS-X 2024.03 + UVM 1.2
计划闭合：VP-OPMAC-001…018 18/18 闭合；豁免 4 项（D2-011/D2-012/D5-002/D5-004），无缺口
覆盖率：func 100%；line 93.2 / cond 86.4 / fsm 88.0 / tgl 72.1（R0171 合并，绑定 R0168）
回归：12×3=36/36 PASS（R0168）；断言 0 失败；replay 2 条入清单
GLS：零延迟 8/8 PASS；SDF typ 0 违例、max 1 条豁免（D5-002）
残余风险：cfg 组合 2 种未覆盖（低风险，D5-004 到期 MV3 后复评）；门级内部节点不可观测
待点选项：无
自检：gate 16 通过；MV3 审阅包材料已备
```
