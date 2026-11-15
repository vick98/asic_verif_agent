/*========================================FILE_HEADER=====================================
# Filename: uvm_tb_common_pkg.sv
# 维护角色: 框架维护者（tb_uvm_common 独占；DUT 平台只 import 不修改）
# 作者：vick
# 邮箱：ykun@yk9811.com
# 是否可综合：否
#-----------------------------------------------------------------------------------------
# VERSION      DATE           AUTHOR           DESCRIPTION
#   1.0     2026-10-23        uvm-gen-writer   initial：UVM 1.2 公共类层
#   1.1     2026-11-06        uvm-gen-writer   W5：编译顺序纳入 hw/uvm_tb_pins_if.sv（事件式电平/脉冲接口）
#   1.2     2026-11-06        uvm-gen-writer   W8：标准寄存器检查族 uvm_tb_csr_excl（排除登记）+
#                                              hw_reset/rw/bit_bash/aliasing/write_all 标准序列基类
#
#-----------------------------------------------------------------------------------------
# Description:
        UVM 公共 package（tb_uvm_common_pkg）：与具体 DUT 无关、可被多个平台复用的基类与工具。
        包含：
          1. uvm_tb_cfg_base     配置对象基类（参数单一来源的落点）
          2. uvm_tb_item_base    事务基类（id/打印/开窗标记）
          3. uvm_tb_env_base     环境基类（cfg 获取）
          4. uvm_tb_test_base    用例基类（objection、用例标记、结果收口）
          5. uvm_tb_scoreboard_base 计分板基类（双 analysis fifo、计数、report_phase 打 RESULT）
          6. uvm_tb_refm_base    参考模型基类（analysis imp + compute 纯函数约定）
          7. uvm_tb_seq_base     sequence 基类（cfg 获取、错误处理）
          8. 覆盖率工具（COV_FP / COV_GROUP 行）与 RAL 连接宏 TB_RAL_CONNECT
          9. 事件接口族 hw/uvm_tb_pins_if.sv（interface 在 package 外编译，见下）：
             中断/alert/事件脉冲类辅助端口的采样/驱动与 wait_level/wait_pulse 事件 API
          10. 标准寄存器检查族（W8）：排除登记类 uvm_tb_csr_excl（寄存器/字段 × 测试类型 ×
              排除方式，支持紧凑文本行装载）与 hw_reset/rw/bit_bash/aliasing 标准序列基类
              （外加 write_all 预写辅助序列）；行为只挂 uvm_reg 前门 API，不依赖具体总线；
              判定由 RAL 镜像值比较产生 uvm_error，序列不自行打印 PASS
        规格引用：
          - rules/tb.md（组件层次/phase/config_db）、rules/ral.md（RAL）
          - rules/refm.md（golden/容差）、rules/sim.md（结果协议）、rules/debug.md（锚点/调试地图）
          只使用 UVM 1.2 与 IEEE 1800.2-2020 共有 API；不写厂商命令。
        编译顺序（见 tb_uvm_common/README.md）：
          uvm_pkg -> uvm_tb_define.svh -> hw/uvm_tb_clk_rst_if.sv -> hw/uvm_tb_pins_if.sv
          -> 本文件 -> DUT 平台
#-----------------------------------------------------------------------------------------
=========================================FILE_HEADER====================================*/
`timescale 1ns/1ps

`include "uvm_macros.svh"
`include "uvm_tb_define.svh"

package tb_uvm_common_pkg;

    import uvm_pkg::*;

    //====== 公共 typedef ==============================================
    // 时钟复位 virtual interface 类型：sim_top 用 config_db 下发，用例/公共基类用同名类型取。
    typedef virtual uvm_tb_clk_rst_if uvm_tb_clk_rst_vif_t;

    // refm 的 analysis imp 后缀（宏必须在 package 作用域展开一次；DUT 侧直接复用该类型）。
    `uvm_analysis_imp_decl(_tb_refm)

    //====== 结果协议：RESULT : PASS/FAIL 的唯一打印出口 =================
    // 兼容面：toolchain 的 parse 只认 "RESULT : PASS/FAIL" 与 "[CASE_END]"，字面量不许改。
    // 一次仿真只打印一行 RESULT（先调用者打印；后面的调用只打摘要，避免多计 result_pass）。
    bit uvm_tb_s_result_reported = 1'b0;

    function automatic void uvm_tb_reset_result();
        uvm_tb_s_result_reported = 1'b0;
    endfunction

    function automatic void uvm_tb_report_result(string scope, int unsigned pass_cnt, int unsigned fail_cnt);
        uvm_report_server srv;
        int unsigned         uvm_err;
        bit                  ok;
        srv     = uvm_report_server::get_server();
        uvm_err = srv.get_severity_count(UVM_ERROR) + srv.get_severity_count(UVM_FATAL);
        // 零比对判 FAIL：一次比对都没做过的仿真不能算通过（空 TB / 激励没进计分板）。
        ok = (fail_cnt == 0) && ((pass_cnt + fail_cnt) > 0) && (uvm_err == 0);
        $display("============================================================");
        $display("INFO: %0t - [CHECK SUMMARY] %s", $time, scope);
        $display("       Total checks : %0d", pass_cnt + fail_cnt);
        $display("       PASS         : %0d", pass_cnt);
        $display("       FAIL         : %0d", fail_cnt);
        $display("       UVM_ERROR    : %0d", uvm_err);
        if (!uvm_tb_s_result_reported) begin
            $display("       RESULT       : %s", ok ? "PASS" : "FAIL");
            uvm_tb_s_result_reported = 1'b1;
        end
        $display("============================================================");
    endfunction

    //====== 定点截取与容差辅助（GOLDEN_TOL 口径，见 rules/tb.md） =========
    // 双方先按规格位宽截取（有符号按符号扩展），再判 |期望-实际| <= tol。
    function automatic longint tb_fixed_trunc(longint value, int unsigned width, bit is_signed = 1'b0);
        longint unsigned mask;
        if (width == 0) begin
            return 0;
        end
        if (width >= 64) begin
            return value;
        end
        mask  = (64'd1 << width) - 64'd1;
        value = value & mask;
        if (is_signed && (((value >> (width - 1)) & 1) == 1)) begin
            value = value | ~mask;    //符号扩展
        end
        return value;
    endfunction

    // 饱和截取：用于参考模型输出与规格饱和边界对齐（饱和界只引用规格/fx 输出）。
    function automatic longint tb_fixed_sat(longint value, int unsigned width, bit is_signed = 1'b0);
        longint max_val;
        longint min_val;
        if (width == 0) begin
            return 0;
        end
        if (width >= 64) begin
            return value;
        end
        if (is_signed) begin
            max_val =  (64'sd1 << (width - 1)) - 64'sd1;
            min_val = -(64'sd1 << (width - 1));
        end
        else begin
            max_val = (64'sd1 << width) - 64'sd1;
            min_val = 0;
        end
        if (value > max_val) begin
            return max_val;
        end
        if (value < min_val) begin
            return min_val;
        end
        return value;
    endfunction

    function automatic longint tb_abs_diff(longint a, longint b);
        longint diff;
        diff = a - b;
        return (diff < 0) ? -diff : diff;
    endfunction

    function automatic bit tb_within_tol(longint exp_val, longint act_val, longint tol);
        return tb_abs_diff(exp_val, act_val) <= tol;
    endfunction

    //====== 覆盖率工具：按功能点打 COV_FP 行（覆盖率闭环与调试地图都读它） ====
    // 行格式：COV_FP: <VP-ID> <covergroup/coverpoint> hit=<0|1>
    // COV_GROUP 行格式与 rules/cov.md 的协议一致：COV_GROUP:<group>:<pct>
    function automatic void uvm_tb_cov_fp(string fp_id, string cg_name, bit hit);
        $display("COV_FP: %s %s hit=%0d", fp_id, cg_name, hit);
    endfunction

    function automatic void uvm_tb_cov_group(string cg_name, real pct);
        $display("COV_GROUP:%s:%0.2f", cg_name, pct);
    endfunction

    //======================== 配置对象基类 =================================
    // 所有可调参数只写在各 DUT 的 <dut>_tb_cfg.svh 里；本基类只固定公共字段的语义。
    virtual class uvm_tb_cfg_base extends uvm_object;
        int unsigned m_seed        = 0;                 //运行 seed（只从 +SEED= 来，禁止写死）
        int unsigned m_timeout_ns  = `TB_TIMEOUT_NS;    //超时口径（ns）
        int unsigned m_drain_cycles = `TB_DRAIN_CYCLES; //排空等待上限（时钟周期）
        bit          m_cmp_enable  = 1'b1;              //比对总开关（ST-02 空跑时关）

        function new(string name = "uvm_tb_cfg_base");
            super.new(name);
        endfunction

        virtual function string convert2string();
            return $sformatf("seed=%0d timeout_ns=%0d drain=%0d cmp=%0b",
                             m_seed, m_timeout_ns, m_drain_cycles, m_cmp_enable);
        endfunction
    endclass

    //======================== 事务基类 ===================================
    // 事务字段分三类：激励（m_*）、采集（m_out_*）、期望（m_exp_*）。
    // 字段与 rand/constraint 由各 DUT 的 <dut>_tb_item.svh 定义（本类只放跨 DUT 公共信息）。
    virtual class uvm_tb_item_base extends uvm_sequence_item;
        string       m_name  = "item";    //事务名称
        int unsigned m_id    = 0;         //事务全局递增编号
        bit          m_watch = 1'b1;      //比对开窗标记：1=参与比对，0=复位/过渡拍不比对
        static int unsigned s_id_cnt = 0; //编号计数器

        function new(string name = "uvm_tb_item_base");
            super.new(name);
            m_name = name;
            m_id   = s_id_cnt;
            s_id_cnt = s_id_cnt + 1;
        endfunction

        virtual function string convert2string();
            return $sformatf("%s id=%0d watch=%0b", m_name, m_id, m_watch);
        endfunction

        // 监控/参考模型分支的公共形状：采集与期望一一配对，残留由 scoreboard 的 check_phase 兜底。
        virtual function bit has_dut_sample();
            return 1'b1;
        endfunction
    endclass

    //======================== 环境基类 ===================================
    // env 只负责装配、config_db 下发与 RAL 连接；不写激励、不写用例特有配置。
    virtual class uvm_tb_env_base extends uvm_env;
        uvm_tb_cfg_base m_cfg;    //配置对象（sim_top 用 uvm_tb_cfg_base 类型 set，子类 $cast）

        function new(string name = "uvm_tb_env_base", uvm_component parent = null);
            super.new(name, parent);
        endfunction

        virtual function void build_phase(uvm_phase phase);
            super.build_phase(phase);
            if (!uvm_config_db#(uvm_tb_cfg_base)::get(this, "", "tb_cfg", m_cfg)) begin
                `uvm_warning("CFG", "env 未拿到 tb_cfg：只用默认值，可能导致超时/容差口径不一致")
            end
        endfunction

        virtual function void end_of_elaboration_phase(uvm_phase phase);
            super.end_of_elaboration_phase(phase);
            // 装配自检：vif 由子组件各自 get；这里只打印拓扑，便于失败时定位。
            `uvm_info("ENV", $sformatf("环境装配完成：%s", get_full_name()), UVM_MEDIUM)
        endfunction
    endclass

    //======================== 用例基类 ===================================
    // 只有用例可以 raise/drop objection（O1）；用例进出与 RESULT 汇总都收口在这里。
    virtual class uvm_tb_test_base extends uvm_test;
        uvm_tb_cfg_base    m_cfg;                    //配置对象（基类类型，子类按需 $cast）
        uvm_tb_clk_rst_vif_t m_clk_rst_vif;          //时钟复位接口（sim_top 下发）
        int unsigned       m_case_pass = 0;          //本用例通过计数（从 scoreboard 同步）
        int unsigned       m_case_fail = 0;          //本用例失败计数（从 scoreboard 同步）
        string             m_case_name = "";         //当前用例名（[CASE_END] 用）
        bit                m_case_open = 1'b0;       //用例是否已开始未结束
        bit                m_result_owner = 1'b1;    //是否由本用例打印 RESULT（多 scoreboard 时只留一处）

        function new(string name = "uvm_tb_test_base", uvm_component parent = null);
            super.new(name, parent);
        endfunction

        virtual function void build_phase(uvm_phase phase);
            super.build_phase(phase);
            if (!uvm_config_db#(uvm_tb_cfg_base)::get(this, "", "tb_cfg", m_cfg)) begin
                `uvm_fatal("CFG", "tb_cfg 未下发：检查 sim_top 的 config_db set 是否在 run_test 之前")
            end
            if (!uvm_config_db#(uvm_tb_clk_rst_vif_t)::get(this, "", "clk_rst_vif", m_clk_rst_vif)) begin
                `uvm_fatal("VIF", "clk_rst_vif 未下发：检查 sim_top 的 uvm_tb_clk_rst_if 例化与 config_db set")
            end
        endfunction

        virtual function void start_of_simulation_phase(uvm_phase phase);
            super.start_of_simulation_phase(phase);
            // 复现所需的最小快照：用例名/seed/时间精度（五元组与激励摘要由 runner 记录）。
            `uvm_info("TEST", $sformatf("开始仿真：test=%s seed=%0d cfg=[%s]",
                                        get_type_name(), m_cfg.m_seed, m_cfg.convert2string()), UVM_LOW)
        endfunction

        // 单用例执行模板：raise -> CASE_BEGIN -> 复位/计数清 -> 启动 sequence -> 排空 -> 汇总 -> CASE_END -> drop。
        // seq/seqr 允许为 null（repro 骨架只回放配置时用），此时只做计数与结果收口。
        virtual task run_case(uvm_phase phase, string case_name,
                              uvm_sequence_base seq, uvm_sequencer_base seqr);
            phase.raise_objection(this, {"start ", case_name});
            m_case_name = case_name;
            m_case_open = 1'b1;
            m_case_pass = 0;
            m_case_fail = 0;
            `TB_CASE_BEGIN(case_name)
            reset_case_stats();
            if (seq != null && seqr != null) begin
                seq.start(seqr);
            end
            wait_drain();
            sync_case_stats();
            `TB_CASE_END(case_name, m_case_pass, m_case_fail)
            m_case_open = 1'b0;
            phase.drop_objection(this, {"done ", case_name});
        endtask

        // 计数清零：DUT 侧 tc_base 覆写为清零 scoreboard 计数。
        virtual function void reset_case_stats();
        endfunction

        // 排空等待：DUT 侧 tc_base 覆写为等 scoreboard 队列空/超时（不要在 check 里等时间）。
        virtual task wait_drain();
        endtask

        // 计数同步：DUT 侧 tc_base 覆写为从 scoreboard 读 pass/fail。
        virtual function void sync_case_stats();
        endfunction

        // 用例中途异常退出时收口，保证 [CASE_END] 与 RESULT 行不丢。
        virtual function void close_open_case();
            if (m_case_open) begin
                `TB_CASE_END(m_case_name, m_case_pass, m_case_fail)
                m_case_open = 1'b0;
            end
        endfunction

        virtual function void report_phase(uvm_phase phase);
            super.report_phase(phase);
            close_open_case();
            if (m_result_owner) begin
                `TB_RESULT(get_full_name(), m_case_pass, m_case_fail);
            end
        endfunction
    endclass

    //======================== 计分板基类 =================================
    // 双 analysis fifo：期望（refm 侧）与实际（monitor 侧）各一路，按配对顺序比对。
    // 计数与 RESULT 只在 report_phase 汇总；check_phase 只做残留/零比对检查，不等时间。
    virtual class uvm_tb_scoreboard_base #(type ITEM = uvm_tb_item_base) extends uvm_scoreboard;
        uvm_tlm_analysis_fifo #(ITEM) m_exp_fifo;    //期望事务
        uvm_tlm_analysis_fifo #(ITEM) m_act_fifo;    //实际采集事务
        int unsigned m_pass_cnt  = 0;                //通过计数
        int unsigned m_fail_cnt  = 0;                //失败计数
        int unsigned m_total_cnt = 0;                //配对比对总数
        bit          m_enable    = 1'b1;             //比对开关（用例可关）

        function new(string name = "uvm_tb_scoreboard_base", uvm_component parent = null);
            super.new(name, parent);
            m_exp_fifo = new("m_exp_fifo", this);
            m_act_fifo = new("m_act_fifo", this);
        endfunction

        // 配对主循环：一路阻塞取期望、一路阻塞取实际；数量不一致的漏比由 check_phase 兜底。
        virtual task run_phase(uvm_phase phase);
            ITEM exp_item;
            ITEM act_item;
            forever begin
                m_exp_fifo.get(exp_item);
                m_act_fifo.get(act_item);
                if (m_enable) begin
                    m_total_cnt = m_total_cnt + 1;
                    check_pair(exp_item, act_item);
                end
            end
        endtask

        // 单对比较：DUT 侧 scoreboard 覆写；默认实现按"未覆写"判 FAIL，避免假绿。
        virtual function void check_pair(ITEM exp_item, ITEM act_item);
            m_fail_cnt = m_fail_cnt + 1;
            `uvm_error("SCB", $sformatf("scoreboard 的 check_pair 未覆写（%s）", get_full_name()))
        endfunction

        // 队列残留：期望/实际任一路还有货即说明漏比。
        virtual function int unsigned pending_count();
            return m_exp_fifo.size() + m_act_fifo.size();
        endfunction

        virtual function void reset_counts();
            m_pass_cnt  = 0;
            m_fail_cnt  = 0;
            m_total_cnt = 0;
        endfunction

        virtual function void check_phase(uvm_phase phase);
            super.check_phase(phase);
            if (pending_count() != 0) begin
                m_fail_cnt = m_fail_cnt + 1;
                `uvm_error("SCB", $sformatf("队列残留 %0d 项（exp=%0d act=%0d），存在漏比",
                                            pending_count(), m_exp_fifo.size(), m_act_fifo.size()))
            end
            if ((m_pass_cnt + m_fail_cnt) == 0) begin
                `uvm_error("SCB", "零比对：一次 check 都没发生，按 FAIL 处理（需构造能到达 scoreboard 的激励）")
            end
        endfunction

        virtual function void report_phase(uvm_phase phase);
            super.report_phase(phase);
            `TB_RESULT(get_full_name(), m_pass_cnt, m_fail_cnt);
        endfunction
    endclass

    //======================== 参考模型基类 ===============================
    // 约定：compute() 是无状态纯函数（不等待时间、不读接口信号、不依赖调用次数）；
    // 输入来自 driver 先广播的事务（drv_ap），输出经 out_ap 送 scoreboard。
    virtual class uvm_tb_refm_base #(type ITEM = uvm_tb_item_base) extends uvm_component;
        typedef uvm_tb_refm_base #(ITEM) this_type;
        uvm_analysis_port #(ITEM) out_ap;    //期望事务输出（-> scoreboard 期望 fifo）
        uvm_analysis_imp_tb_refm #(ITEM, this_type) m_in_imp;    //驱动事务输入

        function new(string name = "uvm_tb_refm_base", uvm_component parent = null);
            super.new(name, parent);
            out_ap   = new("out_ap", this);
            m_in_imp = new("m_in_imp", this);
        endfunction

        // 纯函数约定：子类覆写。基类返回入参并报错误，防止"透传也当模型"混过闸门。
        virtual function ITEM compute(ITEM in_item);
            `uvm_error("REFM", "compute() 未覆写：参考模型仍是透传骨架")
            return in_item;
        endfunction

        // analysis imp 回调：compute 后立即广播，不做时序等待。
        virtual function void write_tb_refm(ITEM in_item);
            ITEM exp_item;
            exp_item = compute(in_item);
            if (exp_item != null) begin
                out_ap.write(exp_item);
            end
        endfunction
    endclass

    //======================== sequence 基类 ==============================
    // sequence 只管激励内容与时序等待；objection 与结果收口在 test。
    virtual class uvm_tb_seq_base #(type ITEM = uvm_tb_item_base) extends uvm_sequence #(ITEM);
        uvm_tb_cfg_base m_cfg;    //配置对象（从 sequencer 上下文取）

        function new(string name = "uvm_tb_seq_base");
            super.new(name);
        endfunction

        // 取配置：拿不到只警告（骨架阶段允许先跑通结构）。
        virtual function void get_cfg();
            if (!uvm_config_db#(uvm_tb_cfg_base)::get(m_sequencer, "", "tb_cfg", m_cfg)) begin
                `uvm_warning("CFG", "sequence 未拿到 tb_cfg，使用默认参数")
            end
        endfunction

        // 随机化返回值必须检查（S4/VR3）：失败时不能静默复用旧值。
        function bit check_randomize(bit ok, string what);
            if (!ok) begin
                `uvm_error("RAND", $sformatf("randomize 失败：%s", what))
            end
            return ok;
        endfunction

        virtual task body();
            `uvm_error("SEQ", "sequence body() 未覆写：激励骨架未填写")
        endtask
    endclass

    //======================== 标准寄存器检查族（W8） ======================
    // 外部依据：OpenTitan csr_excl_item / csr_seq_lib（hw/dv/sv/csr_utils，只读参考）。
    // 思路：寄存器检查 = 标准序列（hw_reset/rw/bit_bash/aliasing）+ 排除项登记，
    // 不做每实例手写。行为只挂 uvm_reg 前门 API（write/read + 镜像值比较），
    // 经由各 <sys>_ral_pkg 的 adapter 走实际总线；序列本身不写任何总线时序。
    // 判定：读回值与 RAL 镜像值比较产生 uvm_error（进公共 RESULT 协议的
    // UVM_ERROR 计数），序列不自行打印 PASS/FAIL。

    // 测试类型（按位测试掩码，可 OR 组合；与 OpenTitan csr_test_type_e 同构）
    typedef enum bit [3:0] {
        TB_CSR_T_INVALID  = 4'h0,
        TB_CSR_T_HW_RESET = 4'h1,    //复位值检查
        TB_CSR_T_RW       = 4'h2,    //前门写读回逐字段比对
        TB_CSR_T_BIT_BASH = 4'h4,    //逐位翻转写读回
        TB_CSR_T_ALIASING = 4'h8,    //地址互扰：写 A 读 B
        TB_CSR_T_NON_INIT = 4'he,    //组合：除 hw_reset 外
        TB_CSR_T_ALL      = 4'hf     //组合：全部测试
    } uvm_tb_csr_test_kind_e;

    // 排除方式（按位排除掩码，可 OR 合并；与 OpenTitan csr_excl_type_e 同构）
    typedef enum bit [2:0] {
        TB_CSR_E_NONE      = 3'b000, //不排除（全检查）
        TB_CSR_E_INIT_CHK  = 3'b001, //排除复位值检查（读仍做，只是不比对）
        TB_CSR_E_WR_CHK    = 3'b010, //排除写读回比对（写仍做）
        TB_CSR_E_CHECK     = 3'b011, //复位值 + 写读回比对都排除（= 掩码模式）
        TB_CSR_E_WRITE     = 3'b100, //排除写（只读化：不写，仍按镜像值比对）
        TB_CSR_E_ALL       = 3'b111  //全排除（= 跳过模式）
    } uvm_tb_csr_excl_kind_e;

    //====== uvm_tb_csr_excl：排除项登记表 ==============================
    // 键 = 寄存器/字段名模式（支持 * ? 通配），值 = {测试类型集合, 排除方式集合}。
    // 同一模式多次登记按位 OR 合并；缺省空表 = 全检查。
    // 紧凑文本行格式（一行一条，供实例侧登记）：
    //     <模式> <测试类型列表> <排除方式> [# 注释]
    //   测试类型列表：hw_reset / rw / bit_bash / aliasing 的逗号组合，或 all / non_init / *
    //   排除方式：    skip（全跳过）/ ro（只读化：不写仍比对）/ mask（掩码：写但比对排除）
    //   例：  CTRL              rw,bit_bash  ro      # CTRL 在 rw/bit_bash 只读化
    //         *.status          *            mask
    //         CFG.EN            hw_reset     skip
    class uvm_tb_csr_excl extends uvm_object;
        `uvm_object_utils(uvm_tb_csr_excl)

        typedef struct {
            bit enable;               //总开关（enable_excl 只翻这一位）
            bit [3:0] tests;          //生效的测试类型集合（OR 合并）
            bit [2:0] kinds;          //生效的排除方式集合（OR 合并）
        } uvm_tb_csr_excl_s;

        local uvm_tb_csr_excl_s m_exclusions[string];

        function new(string name = "uvm_tb_csr_excl");
            super.new(name);
        endfunction

        // 登记一条排除（typed 入口；同一模式按位 OR 合并，不覆盖）
        virtual function void add(string pattern, uvm_tb_csr_test_kind_e tests,
                                  uvm_tb_csr_excl_kind_e kinds);
            bit [3:0] t;
            bit [2:0] k;
            if (pattern == "" || tests == TB_CSR_T_INVALID || kinds == TB_CSR_E_NONE) begin
                `uvm_error("TB_CSR", $sformatf("排除登记非法：pattern='%s' tests=%0d kinds=%0d",
                                               pattern, tests, kinds))
                return;
            end
            t = tests;
            k = kinds;
            if (m_exclusions.exists(pattern)) begin
                t = t | m_exclusions[pattern].tests;
                k = k | m_exclusions[pattern].kinds;
            end
            m_exclusions[pattern] = '{enable:1'b1, tests:t, kinds:k};
        endfunction

        // 登记开关：只翻 enable 位，原登记保留（临时放开某条排除用）
        virtual function void enable_excl(string pattern, bit enable = 1'b1);
            if (m_exclusions.exists(pattern)) begin
                m_exclusions[pattern].enable = enable;
            end
            else begin
                `uvm_warning("TB_CSR", $sformatf("enable_excl：无此排除登记 '%s'", pattern))
            end
        endfunction

        // 紧凑文本行解析（一行一条；空行/注释行忽略；非法行 uvm_error 不中止）
        virtual function void add_line(string line);
            string body;
            string toks[$];
            int    cmt_idx;
            cmt_idx = -1;
            for (int i = 0; i < line.len(); i++) begin
                if (line[i] == "#") begin
                    cmt_idx = i;
                    break;
                end
                if (line[i] == "/" && (i + 1) < line.len() && line[i+1] == "/") begin
                    cmt_idx = i;
                    break;
                end
            end
            body = (cmt_idx > 0) ? line.substr(0, cmt_idx - 1) :
                   (cmt_idx == 0) ? "" : line;
            tokenize(body, toks);
            if (toks.size() == 0) begin
                return;    //空行或纯注释行
            end
            if (toks.size() != 3) begin
                `uvm_error("TB_CSR", $sformatf("排除行格式非法（应为 <模式> <测试类型> <方式>）：%s",
                                               line))
                return;
            end
            add(toks[0], tests_from_str(toks[1]), kind_from_str(toks[2]));
        endfunction

        // 从行队列装载（实例侧：一行一条登记）
        virtual function void load_lines(ref string lines[$]);
            foreach (lines[i]) begin
                add_line(lines[i]);
            end
        endfunction

        // 从整段文本装载（按 \n 切行后逐行 add_line）
        virtual function void load_text(string txt);
            string lines[$];
            uvm_split_string(txt, "\n", lines);
            load_lines(lines);
        endfunction

        // 核心查询：obj（uvm_reg_field / uvm_reg / uvm_reg_block）在 test 测试类型下
        // 是否命中 kind 排除。查找顺序：字段名 -> 所属寄存器名 -> 逐级父 block 名。
        virtual function bit is_excl(uvm_object obj, uvm_tb_csr_excl_kind_e kind,
                                     uvm_tb_csr_test_kind_e test);
            uvm_reg_field fld;
            uvm_reg       rg;
            uvm_reg_block blk;
            if (m_exclusions.size() == 0 || obj == null) begin
                return 1'b0;
            end
            if ($cast(fld, obj)) begin
                if (match_entry(fld, kind, test)) begin
                    return 1'b1;
                end
                rg = fld.get_parent();
            end
            else if (!$cast(rg, obj)) begin
                if (!$cast(blk, obj)) begin
                    return 1'b0;
                end
            end
            if (rg != null) begin
                if (match_entry(rg, kind, test)) begin
                    return 1'b1;
                end
                blk = rg.get_parent();
            end
            while (blk != null) begin
                if (match_entry(blk, kind, test)) begin
                    return 1'b1;
                end
                blk = blk.get_parent();
            end
            return 1'b0;
        endfunction

        function bit is_empty();
            return (m_exclusions.size() == 0);
        endfunction

        function int unsigned size();
            return m_exclusions.size();
        endfunction

        virtual function string convert2string();
            string s;
            s = $sformatf("uvm_tb_csr_excl '%s' (%0d 条)：", get_name(), m_exclusions.size());
            foreach (m_exclusions[p]) begin
                s = {s, "\n    ", p, $sformatf("  tests=%0d kinds=%0d enable=%0b",
                                               m_exclusions[p].tests,
                                               m_exclusions[p].kinds,
                                               m_exclusions[p].enable)};
            end
            return s;
        endfunction

        //--------------------------------------------------------------------
        // 单对象匹配：该 obj 的候选名（短名/点路径/全名）任一命中登记模式，
        // 且登记的 tests 覆盖 test、kinds 覆盖 kind、enable=1，则命中。
        local function bit match_entry(uvm_object obj, uvm_tb_csr_excl_kind_e kind,
                                       uvm_tb_csr_test_kind_e test);
            string cands[$];
            obj_candidates(obj, cands);
            foreach (cands[i]) begin
                if (m_exclusions.exists(cands[i]) &&
                    m_exclusions[cands[i]].enable &&
                    (m_exclusions[cands[i]].tests & test) != 4'h0 &&
                    (m_exclusions[cands[i]].kinds & kind) != 3'b000) begin
                    return 1'b1;
                end
            end
            // 无精确同名键时走通配匹配
            foreach (m_exclusions[p]) begin
                if (!m_exclusions[p].enable ||
                    (m_exclusions[p].tests & test) == 4'h0 ||
                    (m_exclusions[p].kinds & kind) == 3'b000) begin
                    continue;
                end
                foreach (cands[i]) begin
                    if (p != cands[i] && (uvm_re_match(p, cands[i]) == 0)) begin
                        return 1'b1;
                    end
                end
            end
            return 1'b0;
        endfunction

        // obj 的候选名集合：短名（reg.field / reg / block）、点路径、全层次名
        local function void obj_candidates(uvm_object obj, ref string cands[$]);
            uvm_reg_field fld;
            uvm_reg       rg;
            uvm_reg_block blk;
            if ($cast(fld, obj)) begin
                cands.push_back(fld.get_name());
                rg = fld.get_parent();
                if (rg != null) begin
                    cands.push_back({rg.get_name(), ".", fld.get_name()});
                    cands.push_back(fld.get_full_name());
                end
            end
            else if ($cast(rg, obj)) begin
                cands.push_back(rg.get_name());
                cands.push_back(rg.get_full_name());
            end
            else if ($cast(blk, obj)) begin
                cands.push_back(blk.get_name());
                cands.push_back(blk.get_full_name());
            end
        endfunction

        // 空白分词（空格/制表符）
        local function void tokenize(string s, ref string toks[$]);
            string cur;
            byte   c;
            cur = "";
            for (int i = 0; i < s.len(); i++) begin
                c = s[i];
                if (c == " " || c == "\t") begin
                    if (cur != "") begin
                        toks.push_back(cur);
                        cur = "";
                    end
                end
                else begin
                    cur = $sformatf("%s%c", cur, c);
                end
            end
            if (cur != "") begin
                toks.push_back(cur);
            end
        endfunction

        // 测试类型串 -> 位掩码（小写；逗号分隔组合）
        local function uvm_tb_csr_test_kind_e tests_from_str(string s);
            string parts[$];
            bit [3:0] mask;
            string    t;
            mask = 4'h0;
            uvm_split_string(s, ",", parts);
            foreach (parts[i]) begin
                t = parts[i].tolower();
                case (t)
                    "hw_reset"         : mask = mask | TB_CSR_T_HW_RESET;
                    "rw"               : mask = mask | TB_CSR_T_RW;
                    "bit_bash"         : mask = mask | TB_CSR_T_BIT_BASH;
                    "aliasing"         : mask = mask | TB_CSR_T_ALIASING;
                    "non_init"         : mask = mask | TB_CSR_T_NON_INIT;
                    "all", "*"         : mask = mask | TB_CSR_T_ALL;
                    default            : begin
                        `uvm_error("TB_CSR", $sformatf("排除行测试类型非法：%s", t))
                    end
                endcase
            end
            return uvm_tb_csr_test_kind_e'(mask);
        endfunction

        // 排除方式串 -> 排除位掩码（小写）
        local function uvm_tb_csr_excl_kind_e kind_from_str(string s);
            case (s.tolower())
                "skip"             : return TB_CSR_E_ALL;     //全跳过（不写不比对）
                "ro"               : return TB_CSR_E_WRITE;   //只读化（不写，仍比对）
                "mask"             : return TB_CSR_E_CHECK;   //掩码（写，比对排除）
                default            : begin
                    `uvm_error("TB_CSR", $sformatf("排除行方式非法（skip/ro/mask）：%s", s))
                    return TB_CSR_E_NONE;
                end
            endcase
        endfunction
    endclass

    //====== 标准检查序列基类：吃 RAL model + 排除表 ====================
    // 约定：m_model 指向实例 RAL 顶层 block（须已 lock_model）；m_excl 为 null
    // 表示不排除（全检查）。W9 的 gen_ral 用例骨架按"set_model + set_excl + start"消费。
    virtual class uvm_tb_csr_base_seq extends uvm_sequence;
        uvm_reg_block   m_model;      //RAL 顶层 block
        uvm_tb_csr_excl m_excl;       //排除表（null = 全检查）
        uvm_reg         m_regs[$];    //待测寄存器列表（collect_regs 填充）
        uvm_reg_map     m_map;        //默认地址映射
        int unsigned    m_chk_cnt;    //读回比对次数（摘要 info 用，不参与判定）

        function new(string name = "uvm_tb_csr_base_seq");
            super.new(name);
        endfunction

        virtual function void set_model(uvm_reg_block model);
            m_model = model;
        endfunction

        virtual function void set_excl(uvm_tb_csr_excl excl);
            m_excl = excl;
        endfunction

        // 收集顶层 block 下全部寄存器（递归）
        virtual function void collect_regs();
            if (m_model == null) begin
                `uvm_error("TB_CSR", "m_model 未设置：先 set_model(<sys>_reg_block) 且已 lock_model")
                return;
            end
            m_model.get_registers(m_regs);
            m_map = m_model.get_default_map();
            if (m_map == null) begin
                `uvm_error("TB_CSR", "RAL block 未建 map（create_map）或未 lock_model")
            end
        endfunction

        // 寄存器级跳过判断：skip 模式（全排除）命中即整寄存器不进该测试
        virtual function bit reg_skipped(uvm_reg rg, uvm_tb_csr_test_kind_e test);
            if (m_excl == null) begin
                return 1'b0;
            end
            return m_excl.is_excl(rg, TB_CSR_E_ALL, test);
        endfunction

        // 寄存器位宽掩码
        function uvm_reg_data_t width_mask(uvm_reg rg);
            int unsigned n_bits;
            n_bits = rg.get_n_bytes() * 8;
            if (n_bits >= 64) begin
                return '1;
            end
            return (64'd1 << n_bits) - 64'd1;
        endfunction

        // 构造写数据：随机底值；排除写（ro/skip）与只读（RO/NOACCESS）字段的位
        // 保留镜像值（与 OpenTitan get_csr_wdata_with_write_excl 同口径），其余位随机。
        virtual function uvm_reg_data_t make_wdata(uvm_reg rg, uvm_tb_csr_test_kind_e test);
            uvm_reg_data_t wdata;
            uvm_reg_data_t fb_mask;
            uvm_reg_field  flds[$];
            string         acc;
            wdata = $urandom() & width_mask(rg);
            rg.get_fields(flds);
            foreach (flds[j]) begin
                acc     = flds[j].get_access(m_map);
                fb_mask = ((64'd1 << flds[j].get_n_bits()) - 64'd1) << flds[j].get_lsb_pos();
                if (acc == "RO" || acc == "NOACCESS" || acc == "" ||
                    (m_excl != null && m_excl.is_excl(flds[j], TB_CSR_E_WRITE, test))) begin
                    wdata = (wdata & ~fb_mask) |
                            ((flds[j].get_mirrored_value() << flds[j].get_lsb_pos()) & fb_mask);
                end
            end
            return wdata;
        endfunction

        // 构造比对掩码（1=比对）：WO/NOACCESS 字段、UVM_NO_CHECK 字段、
        // mask 模式（init/wr_chk 排除）字段均不比对。
        virtual function uvm_reg_data_t make_cmp_mask(uvm_reg rg, uvm_tb_csr_test_kind_e test);
            uvm_reg_data_t mask;
            uvm_reg_data_t fb_mask;
            uvm_reg_field  flds[$];
            string         acc;
            rg.get_fields(flds);
            foreach (flds[j]) begin
                acc     = flds[j].get_access(m_map);
                fb_mask = ((64'd1 << flds[j].get_n_bits()) - 64'd1) << flds[j].get_lsb_pos();
                if (acc == "WO" || acc == "WOC" || acc == "WOS" || acc == "WO1" ||
                    acc == "NOACCESS" || acc == "" ||
                    flds[j].get_compare() == UVM_NO_CHECK ||
                    (m_excl != null && m_excl.is_excl(flds[j], TB_CSR_E_CHECK, test))) begin
                    mask = mask & ~fb_mask;    //该字段不比对
                end
                else begin
                    mask = mask | fb_mask;     //该字段比对
                end
            end
            return mask;
        endfunction

        // 前门写（write() 默认预测更新镜像，期望值来源随之刷新）
        virtual task wr_reg(uvm_reg rg, uvm_reg_data_t wdata);
            uvm_status_e st;
            rg.write(st, wdata, UVM_FRONTDOOR, m_map);
        endtask

        // 前门读并按掩码比对镜像值：不一致逐字段 uvm_error（判定出口；序列不打 PASS）。
        // 注意 exp 在 read 前取（read() 会以读回值预测刷新镜像）。
        virtual task rd_check(uvm_reg rg, string ctx, uvm_reg_data_t cmp_mask);
            uvm_status_e   st;
            uvm_reg_data_t exp_val;
            uvm_reg_data_t act_val;
            uvm_reg_data_t diff;
            uvm_reg_field  flds[$];
            uvm_reg_data_t fb_mask;
            if ((cmp_mask & width_mask(rg)) == '0) begin
                return;    //整寄存器都不比对（mask 模式排满），只读不判
            end
            exp_val = rg.get_mirrored_value();
            rg.read(st, act_val, UVM_FRONTDOOR, m_map);
            m_chk_cnt = m_chk_cnt + 1;
            diff = (act_val ^ exp_val) & cmp_mask & width_mask(rg);
            if (diff != '0) begin
                rg.get_fields(flds);
                foreach (flds[j]) begin
                    fb_mask = ((64'd1 << flds[j].get_n_bits()) - 64'd1) << flds[j].get_lsb_pos();
                    if (((diff & fb_mask) != '0)) begin
                        `uvm_error("TB_CSR",
                            $sformatf("寄存器读回比对失败[%s] reg=%s field=%s exp=0x%0h act=0x%0h",
                                      ctx, rg.get_full_name(), flds[j].get_name(),
                                      flds[j].get_mirrored_value(),
                                      (act_val >> flds[j].get_lsb_pos()) &
                                      ((64'd1 << flds[j].get_n_bits()) - 64'd1)))
                    end
                end
            end
        endtask

        // 摘要 info（只报规模，不报 PASS/FAIL；判定只由 uvm_error 计数进 RESULT）
        virtual task report_summary(string ctx);
            `uvm_info("TB_CSR", $sformatf("%s 完成：%0d 寄存器，%0d 次读回比对",
                                          ctx, m_regs.size(), m_chk_cnt), UVM_LOW)
        endtask
    endclass

    //------ hw_reset：复位后读全寄存器，比对 RAL 复位值 -------------------
    // 完整口径（可选预写脏值再复位）：先跑 uvm_tb_csr_write_all_seq 写脏全部寄存器，
    // 触发 DUT 复位（clk_rst_if），再启动本序列检查复位值。
    class uvm_tb_csr_hw_reset_seq extends uvm_tb_csr_base_seq;
        `uvm_object_utils(uvm_tb_csr_hw_reset_seq)

        function new(string name = "uvm_tb_csr_hw_reset_seq");
            super.new(name);
        endfunction

        virtual task body();
            collect_regs();
            if (m_map == null) begin
                return;
            end
            foreach (m_regs[i]) begin
                if (reg_skipped(m_regs[i], TB_CSR_T_HW_RESET)) begin
                    continue;
                end
                rd_check(m_regs[i], "hw_reset", make_cmp_mask(m_regs[i], TB_CSR_T_HW_RESET));
            end
            report_summary("hw_reset");
        endtask
    endclass

    //------ write_all：把全部可写寄存器写脏（不检查；hw_reset/aliasing 的预写辅助）
    class uvm_tb_csr_write_all_seq extends uvm_tb_csr_base_seq;
        `uvm_object_utils(uvm_tb_csr_write_all_seq)

        function new(string name = "uvm_tb_csr_write_all_seq");
            super.new(name);
        endfunction

        virtual task body();
            collect_regs();
            if (m_map == null) begin
                return;
            end
            foreach (m_regs[i]) begin
                if (reg_skipped(m_regs[i], TB_CSR_T_ALL) ||
                    (m_excl != null &&
                     m_excl.is_excl(m_regs[i], TB_CSR_E_WRITE, TB_CSR_T_ALL))) begin
                    continue;
                end
                wr_reg(m_regs[i], make_wdata(m_regs[i], TB_CSR_T_ALL));
            end
            report_summary("write_all");
        endtask
    endclass

    //------ rw：前门写随机值，读回逐字段比对 -----------------------------
    class uvm_tb_csr_rw_seq extends uvm_tb_csr_base_seq;
        `uvm_object_utils(uvm_tb_csr_rw_seq)

        function new(string name = "uvm_tb_csr_rw_seq");
            super.new(name);
        endfunction

        virtual task body();
            collect_regs();
            if (m_map == null) begin
                return;
            end
            foreach (m_regs[i]) begin
                if (reg_skipped(m_regs[i], TB_CSR_T_RW)) begin
                    continue;
                end
                wr_reg(m_regs[i], make_wdata(m_regs[i], TB_CSR_T_RW));
                rd_check(m_regs[i], "rw", make_cmp_mask(m_regs[i], TB_CSR_T_RW));
            end
            report_summary("rw");
        endtask
    endclass

    //------ bit_bash：逐位翻转写读回（不写 dc 位，比对走 cmp 掩码） -------
    class uvm_tb_csr_bit_bash_seq extends uvm_tb_csr_base_seq;
        `uvm_object_utils(uvm_tb_csr_bit_bash_seq)

        function new(string name = "uvm_tb_csr_bit_bash_seq");
            super.new(name);
        endfunction

        virtual task body();
            collect_regs();
            if (m_map == null) begin
                return;
            end
            foreach (m_regs[i]) begin
                if (reg_skipped(m_regs[i], TB_CSR_T_BIT_BASH)) begin
                    continue;
                end
                bash_register(m_regs[i]);
            end
            report_summary("bit_bash");
        endtask

        // 逐位翻转：其余位写当前镜像值，只翻第 k 位；两轮（置 1 / 清 0）。
        // 保留镜像值写入保证 RO/排除字段不被扰动；位间互扰由全字段比对暴露。
        virtual task bash_register(uvm_reg rg);
            int unsigned   n_bits;
            uvm_reg_data_t dc_mask;    //不写位（排除写字段）
            uvm_reg_data_t cmp_mask;
            uvm_reg_data_t val;
            uvm_reg_field  flds[$];
            n_bits   = rg.get_n_bytes() * 8;
            dc_mask  = '0;
            cmp_mask = make_cmp_mask(rg, TB_CSR_T_BIT_BASH);
            rg.get_fields(flds);
            foreach (flds[j]) begin
                if (m_excl != null &&
                    m_excl.is_excl(flds[j], TB_CSR_E_WRITE, TB_CSR_T_BIT_BASH)) begin
                    dc_mask |= ((64'd1 << flds[j].get_n_bits()) - 64'd1) << flds[j].get_lsb_pos();
                end
            end
            for (int k = 0; k < n_bits; k++) begin
                if (dc_mask[k]) begin
                    continue;
                end
                repeat (2) begin
                    val = rg.get() & width_mask(rg);
                    val[k] = ~val[k];
                    wr_reg(rg, val);
                    rd_check(rg, "bit_bash", cmp_mask);
                end
            end
        endtask
    endclass

    //------ aliasing：地址互扰（写 A 读 B） -------------------------------
    // 按 chunk 写脏一组寄存器，随后读回全部寄存器比对：未被写的寄存器值必须不变。
    class uvm_tb_csr_aliasing_seq extends uvm_tb_csr_base_seq;
        `uvm_object_utils(uvm_tb_csr_aliasing_seq)

        int unsigned m_chunk_size = 8;    //每次写脏的寄存器组大小

        function new(string name = "uvm_tb_csr_aliasing_seq");
            super.new(name);
        endfunction

        virtual task body();
            uvm_reg wr_list[$];
            uvm_reg rd_list[$];
            int unsigned n_chunks;
            collect_regs();
            if (m_map == null) begin
                return;
            end
            foreach (m_regs[i]) begin
                if (!reg_skipped(m_regs[i], TB_CSR_T_ALIASING) &&
                    (m_excl == null ||
                     !m_excl.is_excl(m_regs[i], TB_CSR_E_WRITE, TB_CSR_T_ALIASING))) begin
                    wr_list.push_back(m_regs[i]);
                end
                if (!reg_skipped(m_regs[i], TB_CSR_T_ALIASING) &&
                    (make_cmp_mask(m_regs[i], TB_CSR_T_ALIASING) & width_mask(m_regs[i])) != '0) begin
                    rd_list.push_back(m_regs[i]);
                end
            end
            if (m_chunk_size == 0) begin
                m_chunk_size = wr_list.size();
            end
            n_chunks = (wr_list.size() + m_chunk_size - 1) / m_chunk_size;
            for (int c = 0; c < n_chunks; c++) begin
                int unsigned lo;
                int unsigned hi;
                lo = c * m_chunk_size;
                hi = (lo + m_chunk_size > wr_list.size()) ? wr_list.size() : lo + m_chunk_size;
                for (int i = lo; i < hi; i++) begin
                    wr_reg(wr_list[i], make_wdata(wr_list[i], TB_CSR_T_ALIASING));
                end
                foreach (rd_list[i]) begin
                    rd_check(rd_list[i], "aliasing",
                             make_cmp_mask(rd_list[i], TB_CSR_T_ALIASING));
                end
            end
            report_summary("aliasing");
        endtask
    endclass

endpackage : tb_uvm_common_pkg

//======================== RAL 连接辅助宏 ===============================
// 用法（env 的 connect_phase；有寄存器时由 env_doc/<sys>_ral_spec.md 记录的生成物提供类型）：
//   `TB_RAL_CONNECT(m_predictor, m_reg_model, m_reg_adapter,
//                   m_env.m_agent.m_monitor.mon_ap, <dut>_item)
// 约定：接 predictor 时关 auto_predict（二选一，不许同时），见 rules/refm.md。
`ifndef TB_RAL_CONNECT
`define TB_RAL_CONNECT(PRED, MODEL, ADAPTER, MON_AP, PRED_ITEM) \
    begin \
        PRED = uvm_reg_predictor#(PRED_ITEM)::type_id::create("m_predictor", this); \
        PRED.map     = MODEL.m_map; \
        PRED.adapter = ADAPTER; \
        MON_AP.connect(PRED.bus_in); \
        MODEL.set_auto_predict(0); \
    end
`endif
