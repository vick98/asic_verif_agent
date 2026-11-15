<!--
========================================FILE_HEADER=====================================
# Filename: tb_uvm_common/README.md
# 维护角色: 框架维护者
# 规格引用: rules/tb.md（平台结构与编译顺序）；rules/sim.md（结果协议）；rules/ral.md（标准寄存器检查族）
# Description: UVM 公共层说明：文件职责、编译顺序、使用方式、锚点约定、与 tbgen.py 的分工
=========================================FILE_HEADER====================================
-->

# tb_uvm_common —— UVM 公共层

> 作者：vick · 邮箱：ykun@yk9811.com

> 本目录是 `asic_verif_agent` 的 UVM 公共层：与具体 DUT 无关、可被多个 DUT 平台复用。
> 维护角色：框架维护者。DUT 平台（`testbench/<dut>/`）只 `import` / 例化，不修改本目录文件。
> 规格引用：`rules/tb.md`（平台结构）、`rules/sim.md`（结果协议）、`rules/ral.md`（RAL 与标准寄存器检查族）。

## 1. 文件与职责

| 文件 | 内容 | 对应规格 |
|------|------|----------|
| `uvm_tb_define.svh` | 纯宏层：时钟/超时/波形/watchdog、`TB_CASE_BEGIN/END`、`RESULT` 汇总、`TB_ERROR/WARN/INFO/DEBUG`、`GOLDEN_TOL` 声明位与截取/容差辅助宏、代码锚点模板 | rules/refm.md（golden/容差）；rules/sim.md（用例记录）；rules/debug.md（锚点） |
| `hw/uvm_tb_clk_rst_if.sv` | 时钟复位接口：内嵌时钟、上电/运行中复位序列、`cb_drv/cb_mon` clocking 块、`drv_skew/mon_skew` | rules/tb.md（时钟复位/平台结构） |
| `hw/uvm_tb_pins_if.sv` | 事件式电平/脉冲接口 `uvm_tb_pins_if #(WIDTH)`：中断/alert/事件类辅助端口的采样与驱动分离（`drive/sample`）+ 事件 API（`wait_change/wait_level/wait_pulse`）+ `TB_PINS_*`/`TB_INTR_*`/`TB_ALERT_*` 使用宏（在 `uvm_tb_define.svh`） | rules/tb.md（辅助端口/平台结构） |
| `uvm_tb_common_pkg.sv` | package：`uvm_tb_cfg_base` / `uvm_tb_item_base` / `uvm_tb_env_base` / `uvm_tb_test_base` / `uvm_tb_scoreboard_base` / `uvm_tb_refm_base` / `uvm_tb_seq_base`；`RESULT`、定点容差、`COV_FP/COV_GROUP` 行、`TB_RAL_CONNECT`；标准寄存器检查族：排除登记类 `uvm_tb_csr_excl` + `hw_reset/rw/bit_bash/aliasing/write_all` 标准序列基类 | rules/tb.md（组件层次）；rules/sim.md（结果协议）；rules/ral.md（标准寄存器检查族，思路借鉴 OpenTitan `csr_seq_lib`/`csr_excl_item`） |
| `README.md` | 本文件：编译顺序、使用方式、锚点约定、与 `framework/tbgen.py` 的分工 | rules/tb.md |

只使用 UVM 1.2 与 IEEE 1800.2-2020 共有 API；不写任何厂商命令、不引用厂商 PLI/宏；
波形只走 Verilog 标准 `$dumpfile/$dumpvars`（编译期 `TB_WAVE_EN` 打开）。

## 2. 编译顺序（唯一合法顺序）

```text
1. uvm_pkg.sv + uvm_macros.svh                仿真器/UVM 库提供（剖面负责 -ntb_opts 等）
2. tb_uvm_common/uvm_tb_define.svh            纯宏，无类
3. tb_uvm_common/hw/uvm_tb_clk_rst_if.sv      interface（必须在 package 之外）
4. tb_uvm_common/hw/uvm_tb_pins_if.sv         interface（事件式电平/脉冲，必须在 package 之外）
5. tb_uvm_common/uvm_tb_common_pkg.sv         package（import uvm_pkg / 公共基类）
6. testbench/<dut>/<dut>_if.sv                DUT interface（clk/rst 由公共 if 提供）
7. testbench/<dut>/<dut>_tb_pkg.sv            cfg/item/rand/seq/comp/agent/env 类
8. testbench/<dut>/tc/<dut>_tc_base.sv        用例基类
9. testbench/<dut>/tc/<dut>_tc_*_test.sv      用例（+uvm_component_utils 注册）
10. testbench/<dut>/<dut>_tb_sim_top.sv       module：if/DUT/config_db/run_test/超时/波形
```

要点：
- `interface` 不能进 package；package 类里用 `virtual <dut>_if` 引用接口类型，编译顺序必须保证 interface 在前。
- 每个 test 类必须 `` `uvm_component_utils `` 注册，否则 `run_test()` 创建失败。
- 用例选择走框架面 `+TC=` / `+SEED=`：`sim_top` 把 `tc_xxx` 补成 `<dut>_tc_xxx` 后调用 `run_test(name)`；
  `+UVM_TESTNAME` 仍被 UVM 标准支持，但回归 runner 不直接使用。
- 全局超时两层：`sim_top` 调 `uvm_root::get().set_timeout(`TB_TIMEOUT_NS, 1)`（`+UVM_TIMEOUT` 可覆盖），
  公共宏 `` `TB_WATCHDOG_INIT `` 兜底防 UVM 自身卡死；超时一律判 FAIL。
- 波形与日志属于运行参数：`TB_WAVE_EN` 决定是否 dump，`+UVM_VERBOSITY` / `+uvm_set_verbosity` 调级；
  TB 代码不自行命名波形文件。

## 3. 使用方式（DUT 平台最小闭环）

```systemverilog
// 1) sim_top（由 framework/tbgen.py 生成的骨架即是此形状）
uvm_tb_clk_rst_if u_clk_rst_if();
<dut>_if          u_dut_if(.clk(u_clk_rst_if.clk), .rst_n(u_clk_rst_if.rst_n));
initial begin
    <dut>_tb_cfg cfg;
    u_clk_rst_if.power_on_reset(3);                                  // 3 拍复位后释放
    uvm_config_db#(uvm_tb_clk_rst_vif_t)::set(null, "*", "clk_rst_vif", u_clk_rst_if);
    uvm_config_db#(virtual <dut>_if)::set(null, "*", "dut_vif", u_dut_if);
    cfg = <dut>_tb_cfg::type_id::create("cfg");
    uvm_config_db#(uvm_tb_cfg_base)::set(null, "*", "tb_cfg", cfg);  // 用基类类型 set，公共基类才能 get
    run_test("");                                                    // 或 run_test(<dut>_tc_xxx)
end
`TB_WATCHDOG_INIT
`TB_WAVE_INIT

// 2) 组件取 vif（在 build_phase；set 必须早于 run_test）
if (!uvm_config_db#(virtual <dut>_if)::get(this, "", "dut_vif", m_vif))
    `uvm_fatal("VIF", "driver 未拿到 dut_vif")

// 3) 用例：objection / CASE 标记 / 结果全部交给基类
class <dut>_tc_tp1_test extends <dut>_tc_base;   // <dut>_tc_base extends uvm_tb_test_base
    `uvm_component_utils(<dut>_tc_tp1_test)
    virtual task run_phase(uvm_phase phase);
        <dut>_seq_smoke seq = <dut>_seq_smoke::type_id::create("seq");
        run_case_item(phase, "CASE-<DUT>-001", seq);   // raise/CASE_BEGIN/start/排空/CASE_END/drop
    endtask
endclass

// 4) scoreboard 覆写 check_pair()；容差只用 fx tol 输出的 GOLDEN_TOL
if (!`TB_GOLDEN_MATCH(exp_item.m_exp_data, act_item.m_out_data)) begin
    m_fail_cnt = m_fail_cnt + 1;
    `TB_ERROR($sformatf("比对失败 exp=%0h act=%0h", exp_item.m_exp_data, act_item.m_out_data))
end else begin
    m_pass_cnt = m_pass_cnt + 1;
end
```

事件接口族（中断/alert/事件脉冲类辅助端口）：

```systemverilog
// sim_top（tbgen 对识别到的 DUT 输出事件端口自动生成此形状）：
wire [7:0] intr_vec_pins_ev;
assign intr_vec_pins_ev = u_dut_if.intr_vec;              //DUT 输出镜像（只读）
uvm_tb_pins_if#(8) u_pins_intr_vec (.pins(intr_vec_pins_ev));
uvm_config_db#(intr_vec_pins_vif_t)::set(null, "*", "pins_intr_vec_vif", u_pins_intr_vec);

// 组件/用例：等一次中断脉冲 / 采样整束（宏在 uvm_tb_define.svh）
`TB_INTR_WAIT_PULSE(m_pins_vif, 0)
if (`TB_INTR_SAMPLE(m_pins_vif) != '0) begin /* … */ end
```

- tbgen 只对「DUT 输出方向」且名字/说明命中保守关键字（中断/alert/事件脉冲）的端口自动例化；
  识别不到的留给手写（识别规则见 `framework/tbgen.py` 的 `find_aux_pins`，绝不猜）。
- TB 驱动方向的事件束手写例化：`drive()` 置 oe 强驱动，`release_pins()` 回三态，默认不与 DUT 竞争。

结果协议（不可改名，回归工具按其计数）：
- `[CASE_START] <case>` / `[CASE_END]   <case> pass=<n> fail=<n>`：每个用例一行；
- `RESULT       : PASS|FAIL`：一次仿真一行（先到先打，后到只打摘要，避免重复计数）；
- 判定：有比对、fail=0、且 `UVM_ERROR/UVM_FATAL` 计数为 0 才是 PASS；零比对判 FAIL。

标准寄存器检查族：

寄存器检查 = 标准序列 + 排除项登记（OpenTitan `csr_seq_lib`/`csr_excl_item` 思路），
不做每实例手写。公共层提供（类都在 `uvm_tb_common_pkg`，行为只挂 `uvm_reg` 前门 API，
经 `<sys>_ral_pkg` 的 adapter 走实际总线）：

| 类 | 作用 |
|----|------|
| `uvm_tb_csr_excl` | 排除项登记表：寄存器/字段名模式（支持 `*` `?`）× 测试类型（hw_reset/rw/bit_bash/aliasing）× 排除方式（skip/ro/mask）；缺省空表 = 全检查 |
| `uvm_tb_csr_hw_reset_seq` | 复位后读全寄存器比对 RAL 复位值（完整口径：`write_all` 写脏 → 触发复位 → 再跑本序列） |
| `uvm_tb_csr_rw_seq` | 前门写随机值读回，逐字段比对（只读/排除写字段的位保留镜像值） |
| `uvm_tb_csr_bit_bash_seq` | 逐位翻转写读回（两轮置 1/清 0），暴露位间互扰 |
| `uvm_tb_csr_aliasing_seq` | 地址互扰：按 chunk 写脏一组寄存器后读回全部，未写的寄存器值必须不变 |
| `uvm_tb_csr_write_all_seq` | 全寄存器写脏辅助（不检查；hw_reset 预写用） |

排除行紧凑文本格式（一行一条，`#`/`//` 后为注释）：

```text
<寄存器/字段名模式> <测试类型列表> <排除方式>
CTRL                rw,bit_bash       ro     # CTRL 在 rw/bit_bash 只读化
*.status            *                 mask   # 通配：状态寄存器写但比对排除（volatile 语义）
CFG.EN              hw_reset          skip   # 复位值检查整体跳过
```

排除方式：`skip` = 该测试整体跳过（不写不比对）；`ro` = 只读化（不写，仍按镜像值比对）；
`mask` = 掩码（写，但比对排除该字段/寄存器）。测试类型列表是
`hw_reset/rw/bit_bash/aliasing` 的逗号组合，或 `all`/`non_init`/`*`。
判定走公共 RESULT 协议：读回值与 RAL 镜像值比较产生 `uvm_error`（进 UVM_ERROR 计数），
序列不自行打印 PASS/FAIL。宏在 `uvm_tb_define.svh`（`TB_CSR_*`）。

实例侧最小用法（配合 `tools/gen_ral.py` 产出的 `regmodel/<sys>_ral_pkg.sv`）：

```systemverilog
// <dut>_tc_csr_test.sv —— extends <dut>_tc_base（extends uvm_tb_test_base）
class <dut>_tc_csr_rw_test extends <dut>_tc_base;
    `uvm_component_utils(<dut>_tc_csr_rw_test)
    virtual task run_phase(uvm_phase phase);
        uvm_tb_csr_excl        excl;
        string                 excl_lines[$];
        `TB_CSR_EXCL_CREATE(excl, "csr_excl");
        excl_lines.push_back("CTRL rw,bit_bash ro");   //一行一条登记（或 load_text 整段装载）
        excl_lines.push_back("*.status * mask");
        `TB_CSR_EXCL_LOAD_LINES(excl, excl_lines);
        `TB_CSR_RUN(uvm_tb_csr_rw_seq, m_reg_model, excl, m_sequencer);  // m_reg_model = <sys>_reg_block
    endtask
endclass
```

注意：
- 序列要求 RAL block 已 `lock_model()`（`gen_ral.py` 生成的 build 里已锁）；
- `TB_CSR_RUN` 第 4 参 sequencer 允许 `null`：寄存器访问走 RAL map 自带 sequencer；
- 排除必须登记才有豁免：`rules/ral.md` 的"标准寄存器测试族必须跑、排除须登记"由
  `tools/gen_ral.py` 用例骨架 + 回归配置闭环；公共层只提供资产，不判断是否跑全。

## 4. 代码锚点约定（与调试地图双向核对）

`framework/gates/debugmap.py` 的 DM1–DM6 与 `debug_doc/{sys}_tb_debug_map.md` 靠可 grep 的锚点对齐。
每个平台文件头必须有 `FILE_HEADER`（用途 / 规格引用 / 维护角色 / 是否生成物 / 变更记录），
类/模块/checker/test/约束/覆盖组上写固定格式锚点：

```text
// SPEC: env_doc/<sys>_env_arch.md §4
// CHECK-ID: CK-001
// CASE-ID: CASE-<DUT>-001
// RAND-ID: R001
// COV-ID: CG_<DUT>_OUT.CP_OUT1
// DBG: <关键信号/检查点/日志关键字>
```

规则：
- 锚点值必须同时出现在调试地图对应表里（DM2 双向一致）；
- 生成物文件头另标 `生成物，请勿手改` 与重生成命令（`framework/tbgen.py`、`tools/gen_ral.py`、`tools/gen_replay.py`）；
- 调试地图的 `组件说明书` 表列固定为 `组件 | 规格章节 | 文件 | 类名 | 职责 | 关键成员 | config_db 路径 | 时钟域 | owner`，
  `检查器与比对节点` 表列固定为 `CHECK-ID | 功能点 | 期望来源 | 实际来源 | 比对时机 | 容差 | 首次错误格式 | 常见误报`
  （与 `framework/templates/chapters.yaml` 的 `columns:` 一致，S6 机械核对）。

## 5. 与 `framework/tbgen.py` 的分工

| 归属 | 内容 |
|------|------|
| `tb_uvm_common/`（本目录，框架维护者） | 与 DUT 无关的宏、基类、时钟复位接口、事件式电平/脉冲接口（`uvm_tb_pins_if`）、覆盖率/RAL 工具、标准寄存器检查族（`uvm_tb_csr_excl` + hw_reset/rw/bit_bash/aliasing/write_all 标准序列）；跨平台唯一来源 |
| `framework/tbgen.py`（生成器） | 读交付包 `extracts/ports.json`、`testpoints.json` 与 `input/<sys>_handoff.yaml`，生成 `testbench/<dut>/` 骨架 + `debug_doc/<sys>_tb_debug_map.md` 骨架；不生成 RAL |
| `tools/gen_ral.py` | 寄存器表 → `regmodel/<sys>_ral_pkg.sv`（block/reg/field/adapter/predictor 骨架）；另可产出标准 CSR 用例骨架（直接 extends 本目录 `uvm_tb_csr_*_seq` 基类） |
| `tools/gen_replay.py` | `cases/<case_id>.json` → `cases/<case_id>_repro.sv` + `cases/<case_id>.mem` |
| DUT 平台填写者（`v_env`/`v_refm`/`v_rand`/`v_cov`） | 补 driver 握手、监视采样、`compute()`、约束、covergroup、用例激励；清掉骨架标记 |

约束：
- 公共层不 import 任何 DUT 平台文件、不出现 DUT 名；DUT 平台不复制公共层代码（防漂移）；
- 公共层改动要单独跑一次平台自测（V11），因为它影响所有平台；
- `tbgen.py` 只生成**全新文件**；已存在文件不覆盖，`force=True` 时先备份再覆盖。
