# 参考模型与检查器

> 作者：vick · 邮箱：ykun@yk9811.com

停点 V7（配置驱动与 UVM 组件实现）与 V8（既有参考模型接入与比对/断言实现）的规则：把 driver/monitor/refm/scoreboard/断言接通，解决"期望从哪来、和谁比、什么时候比"。**本框架只接入既有 C/SV 参考模型，不承担模型算法编写与校准**（方案 §8.3）。产物：`env_doc/{sys}_agent_spec.md`（V7）、`env_doc/{dut}_refm_spec.md`、`{dut}_scb_spec.md`、`{sys}_assert_spec.md`、`{sys}_refm_contract.md`、`testbench/{dut}/comp/`、`model/`（C 模型 + `model_manifest.json`）。模板见 `rules/templates/refm_spec.md`、`scb_spec.md`、`assert_spec.md`、`refm_contract.md`。

## 参考模型独立性

- refm 是"按规格独立算期望"的实现，**不复刻 DUT 实现**：不读 DUT 内部信号、不照抄 RTL 结构、不把 DUT 输出回灌当期望。`compute()` 尽量 `static` 纯函数并标 `// @refm: pure`；输入/输出/拍数/valid 语义写清。
- 期望按事务对齐，不按信号对齐：driver 把**已驱动**事务广播给 refm（`rules/tb.md`），refm 算期望，scoreboard 按事务顺序比对。refm 内不做时序等待，调度与计算分离。
- 独立性是审查项（`VG7` 提示级起步）：发现 refm 与 DUT 同源（复制 RTL、直接读内部层次、透传 `return in;`）即阻断，必须重写或改用 golden/C 模型。

## oracle 矩阵与 refm_mode

`env_doc/{sys}_refm_contract.md` 的"选择模式"章登记 `refm_mode`，只允许：

| refm_mode | 含义 | 前置/兜底 |
|-----------|------|-----------|
| `sv` | 纯 SystemVerilog 参考模型 | 默认首选；算法简单、位宽/定点为主 |
| `sv_partial` | 协议/时序在 SV，部分纯计算接 C 模型 | 契约写明哪段由谁算、边界怎么对齐 |
| `c_model` | 期望由 DPI-C C 模型给出 | `model_manifest.json` 的 digest/version/api 齐（校准材料只作外部交付信息登记，本框架不生产也不要求） |
| `none` | 无 refm，靠断言 + golden/C 模型兜底 | **必须带已入库裁决号**，且 oracle 矩阵每行仍有兜底（sva/golden），不得无兜底签核 |

**oracle 矩阵**：行 = 功能点（`VP-<MOD>-NNN`），列 = `主 oracle | 辅 oracle | 期望来源 | 比对节点 CHECK-ID | 容差`。每个功能点至少一种主 oracle（`scb`/`sva`/`golden`/`c_model`）；`none` 时每行必须有兜底。矩阵与 `scb_spec` 的检查器表、`cov_map.yaml` 的功能点映射能互相对上（`VG1`/`VG2`）。

## 接口契约与拍数

- refm 的输入/输出接口：字段含义、位宽/定点格式（与 `fx` 一致）、有效拍、背压行为、复位值、initial 值；与 DUT 端口的时序关系（端口到端口几拍、是否允许停顿）。
- C 模型与 SV 的边界：谁负责时序、谁负责纯计算；调用时机在 compute 纯函数内，不做时序等待、不重入依赖。
- 状态与复位：refm 有状态时写状态复位条件与复位值；无状态要明确写"无状态"。
- 版本与登记：型号/Python/C 源码摘要、生成脚本、owner；`model_manifest.json` 的 digest/version/api 三要素齐（`VG3`）；变更即摘要变，需重跑 V11/V13。

## C 模型（DPI-C）契约

- 目录 `model/<algo>/`：C 源码 + 头文件 + 构建脚本 + `model_manifest.json`；SV 侧 DPI 声明 `*_dpi_import.svh`。
- 契约写清：DPI 函数签名、参数方向（input/output/inout）、数据类型映射（`bit [W-1:0]` ↔ `uint32_t` 等）、数组/内存所有权、返回码/错误处理、重入与状态、时间单位。
- 构建与加载：构建命令、产物路径、`-sv_lib`/DPI 库由剖面注入；TB 不写厂商参数。
- manifest 字段：`source/binary/digest/version/api（或 entry）/toolchain/data_format/owner`；**digest、version、api 缺一即 `VG3` 阻断**（方案验收 10：缺 API、版本、摘要或接入运行证据必须阻断）。摘要进运行记录 `scope` 与签核五元组。
- **校准**：本框架不编写模型算法、不校准模型。既有校准材料可作为外部交付信息在 `refm_contract` 登记（写明来源与位置），不作为本框架必须生产的产物，闸门不查校准记录。

## scoreboard 规则

`scb_spec` 的"比对通道"等章必须覆盖 **三条件**（`VG4`）：

1. **输出比对**：期望/实际双通道按事务配对；缺失/多余/乱序怎么处理；首错打印 CHECK-ID、期望、实际、差值、seed。
2. **断言通过**：断言失败计入 scoreboard 计数或 `uvm_error`，不单独另算一套通过。
3. **无超时**：有排空与超时检查；期望队列残留、实际缺失在 `check_phase` 判 FAIL；超时判 FAIL。

其他口径：统一计数与汇总（total/pass/fail/UVM_ERROR），只在 `report_phase` 打一行 `RESULT`；复位清计数与队列；比对时机与采样窗口（`m_watch`）一致；不一致记录写进日志并可由 case record 复现；豁免必须带 D 号且到期里程碑。

## 断言规则

- 每条 `assert property` 有 `disable iff (!rst_n)` 复位门控，有 companion `cover property`（防"断言从没触发过"的空过）；失败进计数（`uvm_error`），不得只 `$display`。
- 断言分层与 bind 落点见 `rules/tb.md`；`<dut>_tb_sva.sv` 独立编译单元，排在 DUT 之后。
- `assert_spec` 的"断言清单"表：`断言 ID | 属性 | 时钟/复位 | 层次/bind 落点 | cover 配套 | 功能点 | 失败处置`；断言 ID 与代码锚点一致。
- 门级断言由剖面 `assert_en` 控制；SDF 反标后"同拍"断言的误报风险在 `assert_spec` 的失败处置章说明。

## 容差与 golden

- 容差只来自 `fx tol '<W,I,t>'` 的 `GOLDEN_TOL`（需要参考刻度用 `--ref`）；控制信号精确比较，数据按 `±GOLDEN_TOL` 比较并先截取定点位宽（`rules/tb.md`）。手写整数、写死软容差都阻断（`VG6`）。
- golden 数据放 `testbench/{dut}/data/`，用 `golden register --data … --gen … --inputs …` 登记；被用到但未登记的数据阻断；生成脚本或输入在登记后改过 → 需重新生成，旧数据不得继续当有效期望。
- golden 是**交叉校验/兜底**，不替代 refm：有 refm 时用它抽查交叉核对，无 refm 时按 oracle 矩阵兜底。

## 闸门

V8：`refm`（VG1–VG8）+ `golden`。

| 规则 | 内容 |
|------|------|
| VG0 | 规格文档缺失（refm/scb/assert/contract） |
| VG1 | 功能点无 checker/oracle 归属；无组件实现 |
| VG2 | `refm_mode` 未登记/非法；`none` 无 D 号 |
| VG3 | C 模型 `model_manifest.json` 缺 digest/version/api 之一（不查校准记录） |
| VG4 | scoreboard 缺"输出/断言/超时"三条件之一 |
| VG5 | 断言缺 `disable iff` 或 companion cover |
| VG6 | 容差未用 `fx tol` 输出（提示级起步） |
| VG7 | 参考模型复刻 RTL/透传（阻断） |

## 常见错误

- refm 读 DUT 内部信号或照抄 RTL，导致"自己和自己比"
- `refm_mode=none` 没裁决号，或 oracle 矩阵有空行
- C 模型 manifest 缺 digest/version/api 就进回归；manifest 摘要与运行记录不一致
- scoreboard 只比数据不比控制，或缺失事务不判 FAIL
- 断言没有复位门控/cover，出问题只打印不计数
- 容差手写整数或随用例改软
- golden 数据过期仍当有效期望

## 交付前自检

1. `refm_mode` 已登记；oracle 矩阵每功能点有主 oracle，`none` 有 D 号与兜底
2. refm 独立（不复刻/透传），接口/拍数/valid/复位/定点写清
3. C 模型有契约、manifest（digest/version/api 三要素齐）与接入 sanity 证据（不要求校准记录）
4. scb 三条件齐、统一计数、首错含 CHECK-ID/期望/实际/seed
5. 断言有 `disable iff` 与 cover，失败进计数；bind 落点正确
6. 容差来自 `fx tol`，控制信号精确比较；golden 已登记且新鲜
7. `gate <sys> --stop 7` 通过；`tb_review` 记录已登记
