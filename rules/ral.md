# 寄存器模型

> 作者：vick · 邮箱：ykun@yk9811.com

停点 V6（寄存器模型生成与嵌入）的规则：从交付包寄存器表（即 VPLAN 寄存器清单的机器源）生成 RAL，嵌入平台，接好 adapter/predictor 与前门/后门。产物：`env_doc/{sys}_ral_spec.md`、`regmodel/{sys}_ral_pkg.sv`（生成物）+ RAL 生成器登记。模板见 `rules/templates/ral_spec.md`。寄存器表以交付包 `extracts/registers.json` 与规格书寄存器章为唯一源，**验证侧不自行改地址/位域/属性/复位值**；发现不一致走 V2D 反馈包或裁决。

## 地址映射与寄存器清单

- 表列固定为 `寄存器 | 地址偏移 | 位域 | 属性 | 复位值 | 说明`（与 `chapters.yaml` 的 `columns:` 一致），并且与交付包寄存器表逐行一致（`RAL1`）。
- 地址映射写清：基地址、地址宽度、字节/字寻址（`byte_addressing`）、数据宽度、endianness、每个 `uvm_reg_map` 的 `base`/`n_bytes`；子块/子 map 的偏移与层次。
- 每个寄存器实例必须有 `hdl_path`（后门路径）或明确写"仅前门"；`hdl_path_root` 在 `build()` 里设置，供后门访问（`RAL2`）。
- 未映射地址：adapter 必须返回错误响应（`uvm_reg_bus_op` 的 `status` = `UVM_NOT_OK` 或等价），并在 `ral_spec` 写"未映射地址行为"；静默丢弃或读回 0 不算（`RAL3`）。
- 保留位/只读位/写 1 清零等属性逐位域写；复位值来自规格，不猜。

## 位域与属性

| 项 | 口径 |
|----|------|
| 属性 | `RW/RO/WO/W1C/RC` 等，与规格一致；`volatile`、`rand` 标记要写理由 |
| 位域 | `[msb:lsb]`、占位（保留位也占行）、复位值、读回行为 |
| 访问策略 | 哪些字段影响验证配置（配置轴）、哪些只读状态、哪些有副作用（写 1 清零/自清） |
| 覆盖率 | 哪些字段开启 UVM 内建寄存器覆盖（`include_coverage`），哪些关闭及理由 |

## 前门与后门

- **前门**：用例/sequence 通过总线 item 访问（RAL sequence 或显式 `read/write`）；adapter 完成 `reg2bus`/`bus2reg`；前门访问走真实总线时序，是寄存器功能验证的默认路径。
- **后门**：`uvm_hdl_read/write/deposit` 经 `hdl_path_root` 访问 DUT 内部；用于快速初始化/检查（如预载存储、设置配置寄存器）和门级不可用时的替代。后门路径来自交付包层次，写在 `ral_spec` 的"复位值与后门路径"章。
- 后门使用必须显式说明（哪些用例/哪个阶段），不得用后门绕过本该前门验证的寄存器行为；`mirror` 期望值检查用 `mirror(status, UVM_CHECK)`。
- 后门路径必须在 RTL 与网表都有效：门级层次被优化/改名时，后门用例要按 `rules/gls.md` 的豁免/替代处理。

## predictor 与 adapter

- adapter：`supports_byte_enable`、`provides_responses` 按总线能力设；`reg2bus` 填地址/数据/读写/byte_en，`bus2reg` 回填状态与数据；未映射地址返回错误状态。
- predictor：`uvm_reg_predictor#(bus_item)` 订阅 monitor 的 analysis port 更新镜像；**不许同时 `set_auto_predict(1)` 又接 predictor**（二者只取其一，写进 `ral_spec`）。
- env 在 `build_phase` 建 model、`connect_phase` 接 adapter/predictor；句柄经 `config_db` 或以参数传递，不靠全局变量。
- RAL 嵌入顺序：`create → configure → build → lock_model → reset`；`lock_model()` 之后才允许访问；用例开始前 `m_reg_model.reset()` 使镜像回默认值（聚合 test 每用例前都要 reset）。

## 寄存器覆盖

- 按规格选择开启哪些寄存器的内建覆盖（读/写/位域值）；关闭的要写理由。
- 寄存器覆盖与功能覆盖分开统计：寄存器覆盖反映"字段被访问过"，不等于"字段行为正确"；行为正确由前门读写用例 + 断言/scoreboard 判。
- 覆盖 bin 命名与 `cov_map.yaml` 一致；寄存器覆盖率进 `cov_report` 的"代码覆盖"或单列，不混进功能覆盖。

## 生成物与来源

- `regmodel/{sys}_ral_pkg.sv` 是**生成物**：头部标「生成物，请勿手改」+ 生成命令（含输入寄存器表路径与生成器版本）；生成器（`tools/gen_ral.py` 或引擎提供）与产物同批登记。
- 改寄存器表 → 重生成 RAL → 指纹变化 → V6 退回并级联；不手改生成物。
- `ral_spec` 写"生成物与来源"章：源表路径、生成时间、生成器版本、人工补充部分（如有）在哪、为什么不能生成。

## 闸门

V6：`ral`（RAL1–RAL6）。

| 规则 | 内容 |
|------|------|
| RAL1 | 地址映射/位域/属性/复位值与交付包寄存器表不一致；生成前校验（位域重叠/越界、地址对齐/冲突、非法 access、复位值越位）不通过即拒绝生成 |
| RAL2 | 寄存器实例缺 `hdl_path_root`/后门路径 |
| RAL3 | 未映射地址访问无错误检查 |
| RAL4 | 生成物未登记/未标「生成物，请勿手改」 |
| RAL5 | predictor/adapter 未连接或连接方式矛盾（auto_predict + predictor） |
| RAL6 | 重生成 diff 不为空（RAL 包/C 头文件与源表重生成结果不一致；旧产物头部无重生成命令时跳过不报） |

## 寄存器表输入格式

寄存器表以交付包 `extracts/registers.json` 为机器源，位域列接受两种形态：

- **自由文本**（兼容旧包）：`mode[3:1]:RW:2` 式的行内描述，生成器按既有规则解析，解析时提示"建议结构化"；此类来源无显式位宽，越界校验按 `max(msb)+1` 推导口径执行；
- **结构化字段条目**（推荐）：`[{"name": …, "msb": …, "lsb": …, "access": …, "reset": …}]`，或寄存器对象带显式 `width`/`位宽` 键——此时位域越界、地址对齐/冲突、access 白名单、复位值越位四类校验全部强制，任一失败拒绝生成、不落盘，错误定位到"寄存器×字段"。

同一源表追加产出 `regmodel/<sys>_regs.h`（C 头文件：`BASE_ADDR`/`BYTE_OFFSET`/`BIT_*`/`RESET` 宏，`--base-addr` 提供基址），供参考/比对模型同源复用；C 头文件与 RAL 包同属生成物，登记与标记口径一致。

## CSR 标准族用例骨架

`ral-gen --emit-csr-tests <目录>`（缺省不开）：寄存器表非空且校验通过时，产出 4 份 CSR 标准族用例骨架 `<dut>_tc_csr_{hw_reset,rw,bit_bash,aliasing}_test.sv`（生成物，标头含重生成命令），消费公共层 v1.2 标准序列（`uvm_tb_csr_*_seq` + `TB_CSR_RUN` 宏 + `uvm_tb_csr_excl` 排除表，缺省空=全检查）；寄存器表为空时零产出。闭环口径：**有寄存器表 → gen_ral 产骨架 → 用例计划登记 CSR 标准族用例行（`VC7` 核）→ CASE-ID 回填进回归清单**；"标准族必须跑、排除须登记"，排除只走实例的 excl 行登记，不改公共层。

## 常见错误

- 手改生成的 RAL 包，源表与代码从此分叉
- 地址/位域照旧文档，不与 `extracts/registers.json` 对
- 后门路径写死层次名，RTL 改名后静默失效
- 同时开 auto_predict 与 predictor，镜像被更新两次
- 未映射地址读回 0 当正常
- 用后门代替前门验证寄存器行为

## 交付前自检

1. 寄存器清单与交付包逐行一致（`RAL1`）；地址映射/endianness/字节寻址写清
2. 每个寄存器有前门策略与后门路径（或明确仅前门）；未映射地址报错（`RAL3`）
3. adapter/predictor 已连接且不矛盾（`RAL5`）；`lock_model` 与 `reset` 时序正确
4. RAL 包与 C 头文件是生成物、有标记与重生成命令（`RAL4`）；重生成 diff 为空（`RAL6`）；`ral_spec` 的生成物与来源章完整
5. 寄存器覆盖开关与理由齐；`gate <sys> --stop 8` 通过；`tb_review` 记录已登记
