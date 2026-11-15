/*========================================FILE_HEADER=====================================
# Filename: uvm_tb_define.svh
# 维护角色: 框架维护者（tb_uvm_common 独占；DUT 平台只引用不修改）
# 作者：vick
# 邮箱：ykun@yk9811.com
# 是否可综合：否
#-----------------------------------------------------------------------------------------
# VERSION      DATE           AUTHOR           DESCRIPTION
#   1.0     2026-10-23        uvm-gen-writer   initial：UVM 1.2 公共宏层
#   1.1     2026-11-06        uvm-gen-writer   W5：新增事件接口族使用宏 TB_PINS_* / TB_INTR_* / TB_ALERT_*
#   1.2     2026-11-06        uvm-gen-writer   W8：新增标准寄存器检查族宏 TB_CSR_*（排除表装载/序列启动）
#
#-----------------------------------------------------------------------------------------
# Description:
        UVM 验证平台公共宏层（纯宏，无类、无 package）。
        提供：
          1. 时钟周期、仿真超时、watchdog、波形开关的默认宏（可命令行 +define+ 覆盖）
          2. 日志分级映射：TB_ERROR/TB_WARN/TB_INFO/TB_DEBUG -> uvm_error/warning/info
          3. 用例标记 TB_CASE_BEGIN/TB_CASE_END（[CASE_START]/[CASE_END] 字面量不可改）
          4. 结果汇总 RESULT : PASS/FAIL（TB_RESULT，唯一判定口径）
          5. GOLDEN_TOL 声明位与定点截取/容差比对辅助（值只来自 framework.py fx tol）
          6. 代码锚点注释模板（SPEC/CHECK-ID/CASE-ID/RAND-ID/COV-ID/DBG）
          7. 事件接口族使用宏：TB_PINS_* / TB_INTR_* / TB_ALERT_*（接口在 hw/uvm_tb_pins_if.sv）
           8. 标准寄存器检查族宏：TB_CSR_*（排除表装载/标准序列启动，类在公共 package）
        规格引用：
          - rules/refm.md（golden/容差）、rules/sim.md（用例记录与结果协议）
          - rules/tb.md（时钟/复位/超时）、rules/debug.md（锚点）
        兼容面：RESULT : PASS/FAIL、[CASE_END] 两个协议行由工具链解析，格式一字不能改。
        使用方式：本文件先于 uvm_tb_common_pkg.sv 与各 DUT 平台编译；不写厂商命令。
#-----------------------------------------------------------------------------------------
=========================================FILE_HEADER====================================*/
`ifndef UVM_TB_DEFINE_SVH
`define UVM_TB_DEFINE_SVH

//======================== 默认参数宏（唯一来源：可调参数只在 cfg 里引用这些默认值） ========
// 时钟周期（ns）：公共接口 uvm_tb_clk_rst_if 用它生成唯一时钟源；用例/组件不得自写 always #。
`ifndef TB_CLK_PERIOD
`define TB_CLK_PERIOD       10              //默认时钟周期(ns)
`endif

// 仿真超时（ns）：第一层由 sim_top 设 uvm_root timeout，第二层由 TB_WATCHDOG_INIT 兜底。
`ifndef TB_TIMEOUT_NS
`define TB_TIMEOUT_NS       1000000000      //默认仿真超时(ns)，即 1s
`endif

// 日志级别（0=ERROR 1=WARN 2=INFO 3=DEBUG）：只影响 TB_INFO/TB_DEBUG 的静态开关；
// UVM 侧的细调仍走 +UVM_VERBOSITY 与 +uvm_set_verbosity（见 §2.11）。
`ifndef TB_LOG_LEVEL
`define TB_LOG_LEVEL        2
`endif

// 排空等待上限（时钟周期数）：用例结束等 scoreboard 队列排空，超时按漏比计 FAIL。
`ifndef TB_DRAIN_CYCLES
`define TB_DRAIN_CYCLES     200
`endif

//======================== 波形宏 =========================================================
// 波形是运行参数，不是 TB 逻辑：
//   --wave fsdb → 编译期定义 TB_DUMP_FSDB（driver 侧加 Verdi PLI 与 +nolibcell）：
//                 $fsdbDumpfile/$fsdbDumpvars 落 <TB_DUMP_TAG>_case<N>.fsdb
//   --wave vcd  → 编译期定义 TB_WAVE_EN：$dumpfile/$dumpvars 落 <TB_DUMP_TAG>_case<N>.vcd
// 文件名与消费端（framework/profile_run.py 的运行记录 waves 字段、framework/dbg.py、
// framework/eda_mcp.py 的 fsdb_remote_path）的搜索口径完全一致：前缀 TB_DUMP_TAG
// 缺省 "wave"，case 号来自运行期 plusarg +CASE_ID=<int>（driver 每次仿真递增；
// 没给时按 0）。FSDB 分支只用 $fsdbDumpvars() 无参形式——显式实例名/层次写法
// 实测会丢 DUT 信号（见 toolchain/eda-mcp/README.md §4.1），DUT 子树靠 +nolibcell 保住。
`ifndef TB_DUMP_TAG
`define TB_DUMP_TAG         "wave"
`endif

// 兼容旧名：命名统一走 TB_DUMP_TAG_case<N>；TB_WAVE_TAG 仅保留给既有引用。
`ifndef TB_WAVE_TAG
`define TB_WAVE_TAG         "tb_wave"
`endif

`ifdef TB_DUMP_FSDB
`define TB_WAVE_INIT \
    initial begin : tb_wave_dump \
        integer tb_wave_case; \
        tb_wave_case = 0; \
        void'($value$plusargs("CASE_ID=%0d", tb_wave_case)); \
        $fsdbDumpfile($sformatf("%s_case%0d.fsdb", `TB_DUMP_TAG, tb_wave_case)); \
        $fsdbDumpvars(); \
    end
`elsif TB_WAVE_EN
`define TB_WAVE_INIT \
    initial begin : tb_wave_dump \
        integer tb_wave_case; \
        tb_wave_case = 0; \
        void'($value$plusargs("CASE_ID=%0d", tb_wave_case)); \
        $dumpfile($sformatf("%s_case%0d.vcd", `TB_DUMP_TAG, tb_wave_case)); \
        $dumpvars(); \
    end
`else
`define TB_WAVE_INIT
`endif

//======================== 超时宏 =========================================================
// 第一层：UVM 全局 phase 超时（sim_top 里 uvm_root::get().set_timeout(`TB_TIMEOUT_NS, 1)）。
// 第二层：本 watchdog，防止 UVM phase 机制自身卡死；超时 = FAIL（uvm_fatal 进报告计数）。
// 可用 +TB_TIMEOUT_US=<us> 覆盖；单位换算与旧框架 TB_TIMEOUT_INIT 保持一致。
`define TB_WATCHDOG_INIT \
    initial begin \
        longint unsigned tb_wd_us; \
        tb_wd_us = `TB_TIMEOUT_NS / 1000; \
        void'($value$plusargs("TB_TIMEOUT_US=%0d", tb_wd_us)); \
        #(tb_wd_us * 1000); \
        `uvm_fatal("TIMEOUT", $sformatf("平台 watchdog 超时 %0d us，RESULT : FAIL", tb_wd_us)); \
    end

//======================== 日志分级宏 =====================================================
// 与 rules/sim.md 的结果协议映射表一一对应；禁止在平台代码里裸 $display。
// TB_ERROR 不可屏蔽；TB_WARN 计 warning；TB_INFO/TB_DEBUG 受 UVM verbosity 过滤。
`define TB_ERROR(msg)   `uvm_error("TB", msg)
`define TB_WARN(msg)    `uvm_warning("TB", msg)
`define TB_INFO(msg)    `uvm_info("TB", msg, UVM_MEDIUM)
`define TB_DEBUG(msg)   `uvm_info("TB", msg, UVM_HIGH)

//======================== 用例标记宏 =====================================================
// [CASE_START]/[CASE_END] 是回归工具的识别协议（cases_run 按 [CASE_END] 计数），不可改名。
// [CASE_END] 行必须带 pass/fail 计数；聚合用例（tc_all）要逐用例打，聚合 RESULT 每 seed 一行。
`define TB_CASE_BEGIN(name) \
    `uvm_info("CASE", $sformatf("[CASE_START] %s", name), UVM_LOW)

`define TB_CASE_END(name, pass_cnt, fail_cnt) \
    `uvm_info("CASE", $sformatf("[CASE_END]   %s pass=%0d fail=%0d", name, pass_cnt, fail_cnt), UVM_LOW)

//======================== 结果汇总宏 =====================================================
// 唯一出口：tb_uvm_common_pkg::uvm_tb_report_result()（先打者打印 RESULT 行，后续只打摘要）。
// 判定：pass+fail>0 且 fail==0 且 UVM_ERROR/UVM_FATAL 计数为 0 才 PASS（零比对判 FAIL）。
// 用法：`TB_RESULT("m_scb", m_pass_cnt, m_fail_cnt);
`define TB_RESULT(scope, pass_cnt, fail_cnt) \
    uvm_tb_report_result(scope, pass_cnt, fail_cnt)

//======================== GOLDEN_TOL：声明位与截取/容差辅助 ==============================
// 声明位：容差值只允许来自 `python3 script/framework.py fx tol '<W,I,t>'` 的输出，
// 禁止手写一个与定点格式无关的整数。默认 0 表示未配置（精确比较），由 cfg 覆盖：
//     int unsigned m_golden_tol = `TB_GOLDEN_TOL;   // 只在这里声明一次
// 比对口径（rules/tb.md）：控制信号精确比较；定点数据双方先按规格位宽截取，再判 |差值|<=tol。
`ifndef TB_GOLDEN_TOL
`define TB_GOLDEN_TOL       0               //默认容差(LSB)；由 cfg 按 fx tol 输出覆盖
`endif

// 辅助宏：TB_GOLDEN_TRUNC(值, 位宽) 按位宽截取；TB_GOLDEN_MATCH(期望, 实际[, 容差])
// 只在已 import tb_uvm_common_pkg::* 的作用域使用（函数体在公共 package 里）。
`define TB_GOLDEN_TRUNC(value, width) \
    tb_uvm_common_pkg::tb_fixed_trunc(value, width)

`define TB_GOLDEN_MATCH(exp, act) \
    tb_uvm_common_pkg::tb_within_tol(exp, act, `TB_GOLDEN_TOL)

//======================== 覆盖率行宏 =====================================================
// 按功能点打 COV_FP 行，供覆盖率闭环与调试地图核对；未命中功能点也要打（hit=0）。
`define TB_COV_FP(fp_id, cg_name, hit) \
    uvm_tb_cov_fp(fp_id, cg_name, hit)

`define TB_COV_GROUP(cg_name, pct) \
    uvm_tb_cov_group(cg_name, pct)

//======================== 事件接口族宏（uvm_tb_pins_if） =================================
// 中断/alert/事件脉冲类辅助端口统一走公共接口 uvm_tb_pins_if（hw/uvm_tb_pins_if.sv，
// 编译顺序在 clk_rst_if 之后、公共 package 之前）。vif 是 virtual uvm_tb_pins_if#(W)；
// sim_top 对 tbgen 识别到的 DUT 输出事件端口自动例化并以 key「pins_<端口>_vif」下发。
// 驱动与采样分离：TB_PINS_DRIVE*/释放走 oe 使能（自动例化实例默认全三态，只采样）。
`define TB_PINS_DRIVE(vif, val)            vif.drive(val)
`define TB_PINS_DRIVE_PIN(vif, idx, val)   vif.drive_pin(idx, val)
`define TB_PINS_RELEASE(vif)               vif.release_pins()
`define TB_PINS_RELEASE_PIN(vif, idx)      vif.release_pin(idx)
`define TB_PINS_SAMPLE(vif)                vif.sample()
`define TB_PINS_SAMPLE_PIN(vif, idx)       vif.sample_pin(idx)
`define TB_PINS_WAIT_CHANGE(vif)           vif.wait_change()
`define TB_PINS_WAIT_LEVEL(vif, idx, val)  vif.wait_level(idx, val)
`define TB_PINS_WAIT_PULSE(vif, idx)       vif.wait_pulse(idx)

// 中断类语义包装：电平等待/脉冲等待/整束采样（高有效）。
`define TB_INTR_WAIT(vif, idx)             vif.wait_level(idx, 1'b1)
`define TB_INTR_WAIT_PULSE(vif, idx)       vif.wait_pulse(idx, 1'b1)
`define TB_INTR_SAMPLE(vif)                vif.sample()
`define TB_INTR_SAMPLE_PIN(vif, idx)       vif.sample_pin(idx)

// alert 类语义包装：alert 常见为脉冲成对握手，默认按高有效脉冲等待；整束采样同中断。
`define TB_ALERT_WAIT_PULSE(vif, idx)      vif.wait_pulse(idx, 1'b1)
`define TB_ALERT_WAIT_LEVEL(vif, idx, val) vif.wait_level(idx, val)
`define TB_ALERT_SAMPLE(vif)               vif.sample()

//======================== 标准寄存器检查族宏（W8） ========================================
// 类在 tb_uvm_common_pkg（uvm_tb_csr_excl / uvm_tb_csr_base_seq 及 hw_reset/rw/
// bit_bash/aliasing/write_all 标准序列）。编译顺序：本宏层 -> 公共 package -> RAL 包。
// 排除表缺省空 = 全检查；排除行格式见 uvm_tb_csr_excl 类注释与 README §3。
`define TB_CSR_EXCL_CREATE(var, name) \
    var = uvm_tb_csr_excl::type_id::create(name)

`define TB_CSR_EXCL_ADD(excl, pattern, tests, kinds) \
    excl.add(pattern, tests, kinds)

`define TB_CSR_EXCL_LINE(excl, line) \
    excl.add_line(line)

`define TB_CSR_EXCL_LOAD_LINES(excl, lines_q) \
    excl.load_lines(lines_q)

`define TB_CSR_EXCL_LOAD_TEXT(excl, text) \
    excl.load_text(text)

// 启动一个标准检查序列（宏内建实例名，块级 begin/end 可在 task 内直接用）：
//   `TB_CSR_RUN(uvm_tb_csr_rw_seq, m_reg_model, m_csr_excl, m_sequencer)
// 第 4 参允许 null（reg.write/read 走 RAL map 自带的 sequencer，不依赖本序列挂载点）。
`define TB_CSR_RUN(seq_cls, model, excl, seqr) \
    begin \
        seq_cls tb_csr_seq_inst__; \
        tb_csr_seq_inst__ = seq_cls::type_id::create("tb_csr_seq_inst__"); \
        tb_csr_seq_inst__.set_model(model); \
        tb_csr_seq_inst__.set_excl(excl); \
        tb_csr_seq_inst__.start(seqr); \
    end

// write_all 预写辅助（hw_reset 完整口径：先写脏 -> 触发复位 -> 再 `TB_CSR_RUN(hw_reset)）
`define TB_CSR_WRITE_ALL(model, excl, seqr) \
    `TB_CSR_RUN(uvm_tb_csr_write_all_seq, model, excl, seqr)

//======================== 代码锚点注释模板 ===============================================
// 平台代码的"说明书"靠可 grep 的锚点与 debug_doc/<sys>_tb_debug_map.md 双向核对
// （framework/gates/debugmap.py 的 DM1–DM6）。写法固定为 "// <KIND>: <值>"，一行一个：
//
//   // SPEC: env_doc/<sys>_env_arch.md §接口与连接
//   // CHECK-ID: CK-001
//   // CASE-ID: CASE-<DUT>-001
//   // RAND-ID: R001
//   // COV-ID: CG_<DUT>_OUT.CP_OUT1
//   // DBG: 关键信号/检查点/日志关键字
//
// 每个平台文件头用 FILE_HEADER（用途/规格引用/维护角色/是否生成物/变更记录），
// 生成物另标"生成物，请勿手改"与重生成命令。

`endif //UVM_TB_DEFINE_SVH
