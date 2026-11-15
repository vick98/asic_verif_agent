# 环境架构模板

> 作者：vick · 邮箱：ykun@yk9811.com

对应章节模型的 `env_arch`（停点 V2）。产物：`env_doc/{sys}_env_arch.md`。正文从第 2 章起，章节与顺序以 `framework/templates/chapters.yaml` 的 `env_arch` 条目为准；写法细则见 `rules/env.md`，交付前自检见 `rules/roles/v_plan.md`。

## 2 DUT 顶层与层次

- DUT 名、`scope: sys|module`、顶层与子模块层次（到组件可引用粒度）、交付包来源。
- 端口表列固定为 `名字 | 方向 | 位宽 | 时钟域 | 说明 | 来源`（与 `chapters.yaml` 的 `columns:` 一致），必须与 `extracts/ports.json` 一致（`VA1`）。
- 观测点：可白盒观测的节点、只能看端口的节点、门级不可用的层次引用（标注，V15 不依赖）。

| 名字 | 方向 | 位宽 | 时钟域 | 说明 | 来源 |
|------|------|------|--------|------|------|
| clk | input | 1 | — | 时钟 | extracts/ports.json |
| rst_n | input | 1 | — | 异步复位低有效，同步释放 | extracts/ports.json / spec §3 |
| i_valid | input | 1 | clk | 输入有效 | extracts/ports.json |
| i_data | input | 16（<16,8,t>） | clk | 有符号输入 | extracts/ports.json / fx |
| o_ready | output | 1 | clk | 输出准备 | extracts/ports.json |

## 3 环境划分

| 项 | 内容 |
|----|------|
| env 层次 | `<dut>_tb_env` 下挂 `<dut>_tb_agent`、`<dut>_tb_refm`、`<dut>_tb_scoreboard`、`<dut>_tb_cov_collector` |
| agent | 1 个主动 bus agent（driver+sequencer+monitor）；错误注入 agent（可选） |
| 驱动/采样 | driver 驱动输入；monitor 采样输入/输出；test 持 objection；时钟复位由 `sim_top` 统一 |
| 连接 | driver→refm、refm→scb 期望、monitor→scb/cov 实际，全部在 `connect_phase` |
| 边界 | 只读交付包 `input/handoff/<pkg>/`；新造 UVM 平台；不复用旧 `tb_common` 轻量库 |

写作要点：agent 按接口/时钟域划分；每个功能点能落到 env/agent（`VA2`）；主动/被动写清。

## 4 接口与连接

连接表列固定为 `源 | 目标 | 位宽 | 时钟域 | 说明`。

| 源 | 目标 | 位宽 | 时钟域 | 说明 |
|----|------|------|--------|------|
| `<dut>_if.i_*` | DUT 输入 | 16 | clk | 一一对应，input 初值非 X |
| DUT 输出 | `<dut>_if.o_*` | 16 | clk | monitor 在 cb_mon 采样 |
| `m_mon.mon_ap` | `m_scb.act_fifo` | — | — | analysis 连接 |
| `m_drv.drv_ap` | `m_refm.in_imp` | — | — | 已驱动事务广播 |

写作要点：盖住端口表每个端口；无悬空、两端位宽一致；vif/config_db 路径写清；DFT tie-off（门级）单列。

## 5 配置与寄存器

| 配置项 | 来源 | 默认值 | 合法域 | 非法值/越界行为 | 对应寄存器/参数 | 覆盖 bin |
|--------|------|--------|--------|------------------|------------------|----------|
| m_mode | spec §5 | 00 | 00/01/10 | 2'b11 拒绝并报错 | ctrl.mode | cp_mode.* |
| m_len | spec §4 | 8 | 1–64 | 0/65+ 拒绝 | ctrl.len | cp_len.* |
| m_bp_en | env_arch | 0 | 0/1 | — | cfg knob | cx_bp.* |

写作要点：与 `ral_spec` 寄存器表对应（`VA4`）；配置类字段与配置轴一一对应；合法域进约束、非法值进错误注入用例。

## 6 通过准则

| 功能点 | 通过准则（checker） | 判据来源 | 采样/比对时机 | 失败归属 |
|--------|---------------------|----------|----------------|----------|
| VP-<MOD>-001 | scb:CK-001；sva:a_<name> | spec §4 | 输出事务，m_watch 窗口 | rtl/refm |
| VP-<MOD>-002 | golden:<data>+scb:CK-002 | module_spec §7 | 每拍输出 | rtl/golden |
| VP-<MOD>-003 | sva:a_<name> | spec §6 | 配置写后 1 拍 | env/tb |

写作要点：每条准则落到具体 CHECK-ID/断言名/golden 文件/C 函数（`VA3`）；平台级通过条件三层（单用例/批次/签核）；容差口径写"数据 `fx tol`、控制精确"。

## 7 时钟复位与超时

| 项 | 口径 |
|----|------|
| 时钟 | 公共 `tb_clk_rst_if` 内嵌，周期 `<周期宏>`；单时钟域 clk |
| 复位 | `sim_top` 统一：低 ≥3 周期 → 释放 → 等 1 周期；用例经 vif 等待 |
| 超时 | `set_timeout` + watchdog 两层；超时判 FAIL；wall 上限在剖面 |
| 复位中途 | 公共 `do_reset()` sequence；用例规划登记 |
| 门级 | SDF 反标不改时钟；时序检查开关由剖面控制 |

## 8 覆盖率目标

| 覆盖类 | 目标 | 分级/豁免 | 来源 |
|--------|------|-----------|------|
| 功能覆盖 | 100% 闭合或逐 bin 归因 | 高风险必须闭合；低风险可豁免 | vplan §3 |
| 代码覆盖 | line 80 / cond 70 / fsm 80 / tgl 60（可上调） | 只上调 | `cov_gate.txt` |
| 断言覆盖 | 关键断言 cover 命中 | 未命中说明 | assert_spec |
| 寄存器覆盖 | 按字段开启 | 关闭需理由 | ral_spec |

写作要点：目标按风险分级，不写"越高越好"；与 `cov_plan` 同源。

## 9 回归与签核准则

- 回归分层：冒烟（V12）、每夜全量（V13）、长随机（多 seed、无波形低打印）、GLS 子集（V15）；每层范围、seed 数、日志/波形、并行度写清（细则在 `regress_plan`）。
- 签核准则：vplan 闭合或逐项豁免、全量回归绑定冻结 RTL/网表、功能覆盖闭合/归因、断言零失败、GLS 结论、冻结五元组齐。
- 本文只写准则；阈值与命令在覆盖率计划、回归计划与工具剖面里，数值不手算。
