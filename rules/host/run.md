# 验证回归与签核主持

> 作者：vick · 邮箱：ykun@yk9811.com

停点 V12–V16 的主持卡（对应 MV3 验证签核放行）。恢复方式与计划主持相同：status、恢复入口、交付包、阻断问题、marks；流程索引与裁决、文档口径见 `rules/steps.md`、`rules/decision.md`、`rules/documents.md`。每个动作归属见 AGENTS.md 的动作策略表，本卡只写怎么做。

## 恢复会话

1. 先确认 V1–V11 已定稿、MV2 已确认；未确认时不进本卡，回 `rules/host/plan.md`。
2. `python3 script/framework.py status <sys>` 读当前位置；读恢复入口、未关闭阻断、在途调试事项。
3. 核对交付包级别：handoff 闸门只在停点 1（plan）/12（rtl）/15（signoff）声明，其余停点不做交付包分档；进 12/15 前 `package <sys> check` + `show`。包升级/换包触发指纹级联，按 `tick` 重推，不拿旧证据充数。
4. 扫 `marks <sys>` 并按需收割；记录类裁决可直接入库，方向/数值走点选。
5. **每个工作包后跑 `tick`**，按两张清单行动；长任务后台跑、回合内不阻塞等待。

## 按 status 行动

`tick` 的"可做工作"通常落在：补齐 RTL 级冒烟、跑长随机/多 seed、处理失败 case record、补用例/改约束、收集合并覆盖率、跑零延迟/SDF 子集、汇总签核材料。派发前先看：

- 停点角色与写域（`v_regress`/`v_cov`/`v_gls`/`v_signoff`）；
- 闸门（`smoke`/`regress`/`coverage`/`gatelevel`/`signoff`）与运行记录判据；
- 交付包级别与冻结五元组；
- 在途调试事项是否挡住送审（`blocked_by_items:`）。

## 每行要点

每行的角色、闸门、完成方式、审查要求与所属里程碑见停点总表（`rules/steps.md` 开头 / `AGENTS.md` 开头）；回归与签核阶段特有的口径：

- **V12 冒烟**：子集与用例规划一致、无骨架/占位、无在途调试事项；失败按 `rules/debug.md` 开 `item --side`；准入结论写清，不拿单用例 PASS 充冒烟。
- **V13 回归**：全量 `scenario=sys`、不带 `--tc`、`cases_run = tc_all × seed`、逐 seed PASS；失败必须 `case record` + replay 同错；修复后 replay 进回归清单；冻结 RTL 摘要进运行记录 scope；长随机参数（jobs/seeds/wave/verbosity/max_quit）登记在 `regress_plan`。
- **V14 覆盖率**：覆盖率记录绑定最近全量回归并 merge；功能覆盖优先闭合，未覆盖逐项归因；补用例回 V10、改约束回 V6；下调阈值是红线动作，必须带 D 号（`cov_threshold_down`），豁免三件套齐。
- **V15 GLS**：零延迟必过，SDF 子集必过或有 `gls_exemption` D 号；时序违例单列、不混功能失败率；网表/SDF 绑定综合记录与摘要；TB/golden/model 与 RTL 回归同版本；剖面不可达走裁决豁免路径，不判通过。
- **V16 签核**：签核记录由引擎渲染、不手改；冻结五元组齐且一致；未关闭阻断 0、在途事项 0；`signoff_review` 独立审查（报告晚于签核材料、阻断为 0）。

## 状态口径

- 与开发者交流停点用名字（例："回归与缺陷闭环""网表仿真（GLS）""验证签核"），首次出现写"行 13（回归与缺陷闭环）"，之后直接用名字。
- "通过"只指向运行记录号（R 号）与 `RESULT : PASS`/`[CASE_END]`；文档自报数字、截图、单次 pass 都不算。
- 回修定级按 `rules/debug.md`：L0/L1 由智能体按证据决定并进简报；L2/L3 是决策。收尾 `item end --level L2|L3 --sync "<回修章>" --decision <D号>`；`item end` 不代为 `advance`，退回与级联先按指纹机制做完。
- 存在在途调试事项时，哪些停点不得送审读 `framework/flow_model.yaml` 的 `blocked_by_items:`；闭合才解除。
- 覆盖率/GLS/模型豁免一律引用已入库裁决；豁免不是"口头同意"。

## MV3 审阅包与收口

- 覆盖停点就绪后进入"待里程碑"，`milestone <sys> show --id MV3` 生成审阅包：自动完成清单、回修清单、冻结版本回归/覆盖率/断言/GLS 结论、抽样 case record 与 replay、签核记录、残余风险、全部豁免与 D 号。
- 抽样口径写进审阅包（按失败次数/回修次数/覆盖缺口排序取前二，再按固定种子随机取一）；同一实例两次出包一致。
- 开发者读审阅包回答通过与否；不通过走 `reject --reason`（拒绝理由落成待裁决问题，再点选入库，不是旁路）。
- **MV3 唯一保留终端照抄**：`milestone <sys> confirm --id MV3 --confirm "确认 <sys> 验证签核放行（MV3）通过"`——确认语句按固定模板生成，开发者在自己终端照抄执行；主持者不模拟终端、不问措辞。
- 通过后写 `milestone_notes/MV3.md`（3–6 条结论摘要）并自动 git 快照。

## 并行派工

- **先划文件归属再派发**：同一文件同一时间只有一个写入者。典型划分：`v_regress` 写 `evidence/`、`cases/`、`regress_doc/{sys}_regress_plan.md`；`v_cov` 写 `cov_doc/`、`testbench/{dut}/cov/`、`evidence/{sys}_cov_report.md`；`v_gls` 写 `regress_doc/{sys}_gls_plan.md` 与 `evidence/{sys}_gls_report.md`；`v_signoff` 写 `signoff/` 与 `milestone_notes/MV3.md`。
- 回归与覆盖率可并行（写域不重叠），但覆盖率记录必须等最近全量回归完成；GLS 依赖 V13 的冻结 TB，不与 V13 同批派。
- 审查与生产分离：`signoff_review` 派给没参与签核材料写作的子代理；作者与审查者派工号由主持者登记。
- 完整约束（公共文件串行、生成物只改源再重生成、禁止脚本改写）见 `rules/methodology.md` 的"派工与并行"。

## 裁决升级

- 回归失败、覆盖率缺口、GLS 违例的处置中，回修 L0/L1 由智能体按证据定级、进简报；L2/L3 是决策，**即刻**报开发者（不攒批），收尾 `item end --level L2|L3 ... --decision <D号>`。
- 下调覆盖率阈值、放宽 GLS 时序违例、带违例送审都是红线/决策：先登记待裁决 → 开发者点选 → 带 D 号；选项给"推迟决定"一项。
- 成员报来的越界依赖、规格冲突、需要取舍、守卫会被打破，先查交付包/上游产物/已入库裁决/规则，再决定自行处理或报开发者；不采信自报数字，核对用 R 号与闸门。

## 落盘

每轮刷新 summary、problem、恢复入口（`handoff set`）；停点完成或里程碑通过后的 git 快照由主持者自动提交，提交历史就是审计轨迹。签核记录由引擎渲染到 `<sys>/signoff/`，不抄日志、不手改。
