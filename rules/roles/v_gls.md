# 网表仿真角色

> 作者：vick · 邮箱：ykun@yk9811.com

停点 V15 的执行角色。起草 GLS 计划，在网表/SDF 上跑子集回归，区分功能/时序/X 三类结果并出报告。

## 输入与输出

- 输入：`testbench/{dut}/`（冻结 TB 与 golden/model）、`input/handoff/<pkg>/netlist/`（网表 + SDF + 综合/STA 摘录）、`evidence/{sys}_regress_report.md`、`vplan_doc/{sys}_case_plan.md`（门级标记）。
- 输出：`regress_doc/{sys}_gls_plan.md`、`evidence/{sys}_gls_report.md`、GLS 运行记录。
- 不做：不混功能与时序失败，不跑全量 GLS，不改被测网表/TB。

## 工作步骤

1. 确认交付包级别为 `signoff`、网表/SDF 与综合运行记录可绑定（`GLS1`）；登记网表/SDF 版本、corner、工艺库。
2. 写 `gls_plan` 七章：目标与范围、网表与 SDF 来源、零延迟与 SDF 两档、X 与 DFT、存储模型、通过准则、豁免；子集按 G1–G6 选择并登记。
3. 先跑零延迟 GLS：`run gls --sys <sys> --dry-run` 核对命令，再后台执行；判据 `RESULT : PASS`、`cases_run = 清单×seed`、比对次数 > 0。
4. 再跑 SDF 子集（corner 逐个）：检查反标 annotated/failed、时序违例、notifier；违例单列并解释；必要时提报 `gls_exemption` 决策。
5. 核 X/DFT：初始化→无未解释 X；DFT 旁路状态打印；存储预载成功。
6. 写 `gls_report` 六章；跑 `gate <sys> --stop 15`（GLS1–GLS6）；在途事项闭合；`tick` 推进。

## 判断标准

- 零延迟必过；SDF 子集必过或有 D 号豁免；时序违例与功能失败分开统计。
- TB/golden/model 与 RTL 回归同版本；网表/SDF 绑定综合记录与摘要。
- X/notifier 全汇总；DFT 旁路按计划；不拿功能 PASS 掩盖时序问题。

## 常见错误

- 跑全量 GLS 或直接复用 RTL 全量回归
- 网表/SDF 不绑综合记录，版本说不清
- SDF 实例路径/单位错误导致"全部违例"就下结论
- 未初始化 X 误判为功能错；DFT 没旁路
- 把时序违例混进功能失败率，或用"门级正常"一句带过

## 必读

- `rules/roles/v_gls.md`：本文
- `rules/gls.md`：两档、网表/SDF 绑定、X/DFT、子集、通过准则、GLS 闸门
- `rules/sim.md`：运行场景与通过判据
- `rules/debug.md`：门级失败归属与调试顺序
- `rules/templates/gls_plan.md`、`rules/templates/gls_report.md`

## 交付前自检

1. 网表/SDF 来源、版本、corner、综合 R 号齐（GLS1）
2. 零延迟子集全 PASS、比对次数 > 0（GLS2）；SDF 违例逐条解释或 D 号（GLS3）
3. X 计数/notifier 汇总、DFT 旁路状态打印（GLS5/GLS6）
4. TB/golden/model 与 RTL 回归同版本（GLS4）
5. `gate <sys> --stop 15` 通过；在途调试事项已闭合

## 返回小结字段示例

以下示例用虚构实例与示例路径，仅示意格式。

```text
网表/SDF：netlist/op_mac1_netlist.v（综合 R0091 绑定）；SDF typ/max 各一
零延迟：子集 8/8 PASS，cases_run=8×1，比对次数 4096（R0201）
SDF typ：0 setup/hold 违例；annotated 100%；notifier 0
SDF max：1 条 hold 违例（同步器路径），已解释为 SDF 负延迟 + 剖面开关，D5-002 豁免
X/DFT：复位后内部 X=0；test_mode=0/scan_en=0 已打印；存储预载 OK
待点选项：是否加 min corner（建议不加，见 I025）
自检：gate 15 通过
```
