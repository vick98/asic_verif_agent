# GLS 计划模板

> 作者：vick · 邮箱：ykun@yk9811.com

对应章节模型的 `gls_plan`（停点 V15）。产物：`regress_doc/{sys}_gls_plan.md`。正文从第 2 章起，章节与顺序以 `framework/templates/chapters.yaml` 的 `gls_plan` 条目为准；规则见 `rules/gls.md`，交付前自检见 `rules/roles/v_gls.md`。

## 2 目标与范围

- 目标：零延迟功能等价、SDF 时序检查、X/DFT 可控、存储初始化正确。
- 范围：GLS 子集（用例清单）与不做的项（全量 GLS、扫描/ATPG、功耗/UPF）。
- 与 RTL 回归的关系：复用冻结 TB/golden/model，只换 DUT 网表与反标；不复用全量用例。

## 3 网表与 SDF 来源

| 项 | 内容 |
|----|------|
| 交付包 | <pkg-id>（level=signoff） |
| 网表 | `input/handoff/<pkg>/netlist/<sys>_netlist.v`，摘要 <sha> |
| 工艺库 | <lib> 版本 |
| SDF | `<dut>.sdf`（typ/min/max 各一），实例路径 `<tb>.<dut_inst>` |
| 综合/STA 记录 | 开发侧 R 号与结论（摘录） |
| TB/golden/model | 与 RTL 回归同版本（`GLS4`） |

写作要点：网表/SDF 绑定综合运行记录与摘要（`GLS1`）；换包/网表变触发 V15 指纹失效。

## 4 零延迟与 SDF 两档

| 档位 | 网表 | SDF | 目的 | 判据 |
|------|------|-----|------|------|
| 零延迟功能 GLS | 综合网表 | 不反标 | 综合后功能等价、X/DFT 正确 | 子集全 PASS，比对次数 > 0 |
| SDF 时序 GLS | 综合网表 | 反标（typ/max 或 min/max） | 时序检查、复位/关键路径 | 无未解释 setup/hold 违例；notifier 汇总 |

写作要点：零延迟不过不进 SDF；corner 选择与理由写清；两档分别出运行记录。

## 5 X 与 DFT

- X 处理：初始化序列（复位覆盖所有寄存器、存储预载）；`xprop` 开关；输出 X 计 fail；复位后内部 X 扫描白名单。
- DFT 旁路：`test_mode=0`、`scan_en=0`、`scan_rst_n=1`，不启动 scan 时钟；旁路状态打印。
- 网表含 UPF/隔离单元时的 tie-off/行为模型；不覆盖项写清。

## 6 存储模型

- 存储宏/行为模型来源与版本；`$readmemh` 预载文件与摘要；预载失败 `uvm_fatal`。
- 存储初始化时序（复位前/后）；未初始化存储导致的 X 归因。

## 7 通过准则

1. 功能：`RESULT : PASS`，`cases_run = 清单用例数 × seed 数`（门级 1–2 seed），比对次数 > 0。
2. 时序：时序违例计数 = 0；SDF annotated 覆盖率 100%、failed = 0（或逐条解释）。
3. X：输出无 X；复位后内部 X 扫描 = 0 或白名单。
- 子集选择按 G1–G6：只选 vplan `gate: true`、不依赖层次引用/`force`/`$deposit`、不用 `#delay` 激励、不选纯覆盖率长跑、覆盖复位/基本/边界/错误/背压、必须是 vplan 用例子集。

## 8 豁免

- 时序违例豁免走 `gls_exemption`（决策）：D 号、逐条违例、解释、到期；不豁免功能失败与未解释 X。
- 零延迟失败不适用豁免。
- 剖面 `unavailable`（工具/网表不可达）走裁决豁免路径并写证据缺口，不判通过。
