# 网表仿真（GLS）

> 作者：vick · 邮箱：ykun@yk9811.com

停点 V15 的规则。GLS 复用 RTL 平台，在综合网表（零延迟/SDF）上证明"综合后功能等价 + 时序可接受 + X/DFT 可控"。**GLS 不复用 RTL 全量回归**，只跑子集；零延迟必过，SDF 子集必过或有 D 号豁免；**时序违例单列，不混进功能失败率**。产物：`regress_doc/{sys}_gls_plan.md`、`evidence/{sys}_gls_report.md`。模板见 `rules/templates/gls_plan.md`、`gls_report.md`。

## 目标与范围

- 零延迟功能 GLS：证明综合网表功能与 RTL 一致、X/DFT 连接正确、复位/初始化正确。
- SDF 时序 GLS：反标后检查 setup/hold/脉冲宽度，验证复位/关键路径/跨时钟；不追求覆盖率。
- 范围：GLS 子集清单（`G1–G6` 选择规则）与不做的项（全量 GLS、扫描测试/ATPG、功耗/UPF）写清楚。

## 网表与 SDF 来源

- 网表与 SDF 来自开发侧 signoff 级交付包（`input/handoff/<pkg>/netlist/`，含综合/STA 运行记录摘录与版本），随包导入并登记清单摘要；包升级/网表变 → V15 指纹失效并级联。
- **绑定**：GLS 运行记录必须绑定综合运行记录（`GLS1`）与网表/SDF 摘要；网表版本、工艺库版本、SDF corner、代码修订写进报告。
- SDF 反标：实例路径必须与仿真层次一致；`+sdfverbose` 检查 annotated/failed 计数（failed 必须查）；时间单位与平台 `timescale` 一致；负 setup/hold 需剖面开 `neg_tchk`；多 corner 每 corner 一个 SDF 文件。
- TB/golden 版本必须与 RTL 回归一致（`GLS4`）：同一份 `testbench/`、同一份 `data/`、同一份 refm/C 模型；不一致不得用 GLS 结论。

## 零延迟与 SDF 两档

| 档位 | 网表 | SDF | 目的 | 判据 |
|------|------|-----|------|------|
| 零延迟功能 GLS | 综合网表 | 不反标 | 综合后功能等价、X/DFT 正确 | 子集全 PASS、比对次数 > 0；X 计数可解释 |
| SDF 时序 GLS | 综合网表 | 反标（typ/min/max） | 时序检查、复位/关键路径 | 无未解释 setup/hold 违例；notifier 汇总 |

- 两档分别出运行记录与报告；零延迟不过不进 SDF。
- SDF corner 选择：setup 用 max、hold 用 min，功能回归常用 typ/max；每 corner 单独结果。
- 平台适配由剖面控制：`+define+GLS`、`$sdf_annotate` 参数、时序检查开关、X 传播（`xprop`）、DFT 旁路、存储模型、GLS 子集清单；规则与 TB 不出现厂商命令字面量。

## X 与 DFT

- **X**：SDF 反标后未初始化寄存器/多驱动可能传播 X；先跑初始化序列（复位覆盖所有寄存器、存储 `$readmemh` 预载），再开比对窗口。输出 X 计 fail（`$isunknown` 检查），复位后内部 X 扫描计数按白名单归因；未解释的 X 不得放过。
- **DFT/scan**：功能 GLS 强制旁路（`test_mode=0`、`scan_en=0`、`scan_rst_n=1`，不启动 scan 时钟），旁路状态在 `start_of_simulation_phase` 打印；scan/ATPG 不在本停点范围。网表含 UPF/隔离单元时用 tie-off 或行为模型，并写进计划。
- notifier 与 timing violation 分开统计：notifier 汇总进报告，时序违例单列表。

## GLS 子集与通过准则

子集选择（写进 `gls_plan` 或清单文件，闸门校验）：

| 规则 | 内容 |
|------|------|
| G1 | 只选 vplan 里 `gate: true` 的用例 |
| G2 | 不选依赖层次引用/`force`/`$deposit` 的用例 |
| G3 | 不选用 `#delay` 做激励时序的用例（门级延迟变化会改变行为） |
| G4 | 不选纯覆盖率/压力型长跑用例 |
| G5 | 至少覆盖：复位、基本功能、边界、一个错误路径、一个背压/并发场景 |
| G6 | 子集必须是 vplan 用例集合的子集；出现未登记用例即阻断 |

**通过准则（三条并列，缺一不可）**：

1. 功能：`RESULT : PASS`，`cases_run = 清单用例数 × seed 数`（门级通常 1–2 个 seed），比对次数 > 0。
2. 时序：时序违例计数 = 0；SDF annotated 覆盖率 100%、failed = 0（或逐条解释）。
3. X：输出无 X；复位后内部 X 扫描计数 = 0 或按白名单归因。

## 违例与豁免

- 时序违例单列：每条违例给 path/实例、corner、slack、是否违例原因（SDF 单位/路径写错/SDF 与网表不匹配/真实时序问题）、影响用例；不混进功能失败率，也不拿功能 PASS 掩盖。
- 豁免动作 `gls_exemption`（决策）：必须开发者点选入库，D 号进计划与报告；豁免仅针对已解释的时序违例/工具伪违例，不豁免功能失败与未解释 X。
- 零延迟 GLS 的失败不适用豁免（功能不等价必须回开发侧或修平台）；SDF 子集失败优先查反标/初始化/DFT，再判断是否豁免。
- 门级特有失败（X、延迟、DFT、网表编译缺库）按 `rules/debug.md` 归属，不改 scoreboard 迁就门级；采样时刻问题用 `cb_mon` skew 修正，不改比对逻辑。

## 闸门

V15：`handoff`（signoff 级）+ `gatelevel`（GLS1–GLS6）。

| 规则 | 内容 |
|------|------|
| GLS1 | 网表/SDF 未绑定综合运行记录与摘要 |
| GLS2 | 零延迟 GLS 未通过 |
| GLS3 | SDF 时序违例未解释且无 D 号 |
| GLS4 | GLS 与 RTL 回归的 TB/golden/model 版本不一致 |
| GLS5 | X/notifier 未汇总 |
| GLS6 | DFT/scan 模式未按计划旁路/覆盖 |

## 常见错误

- 全量跑 GLS，或把 GLS 失败当 RTL 功能回归失败
- 网表/SDF 不绑综合记录，签核时说不清版本
- SDF 实例路径写错只 warning 不查；单位不一致导致"全部违例"
- 未初始化寄存器 X 传播，误判为功能错
- DFT 没旁路，scan 模式污染功能结果
- 时序违例用一句"门级正常"带过，没有逐条解释

## 交付前自检

1. 网表/SDF 来源、版本、corner、综合 R 号齐（`GLS1`）
2. 零延迟子集全 PASS、比对次数 > 0（`GLS2`）；SDF 子集违例逐条解释或 D 号豁免（`GLS3`）
3. X 计数/notifier 汇总、DFT 旁路状态打印（`GLS5`/`GLS6`）
4. TB/golden/model 与 RTL 回归同版本（`GLS4`）
5. GLS 计划与报告章节齐；`gate <sys> --stop 15` 通过；在途调试事项已闭合
