/*========================================FILE_HEADER=====================================
# Filename: hw/uvm_tb_clk_rst_if.sv
# 维护角色: 框架维护者（tb_uvm_common 独占；DUT 平台只例化不修改）
# 作者：vick
# 邮箱：ykun@yk9811.com
# 是否可综合：否
#-----------------------------------------------------------------------------------------
# VERSION      DATE           AUTHOR           DESCRIPTION
#   1.0     2026-10-23        uvm-gen-writer   initial：内嵌时钟/复位序列与 clocking 块
#
#-----------------------------------------------------------------------------------------
# Description:
        时钟复位公共接口：全平台唯一的时钟源与复位序列来源。
        提供：
          1. 内嵌时钟生成（always #(CLK_PERIOD/2)），组件/用例禁止自写 always # 或 forever #；
          2. 复位序列 power_on_reset()/do_reset()：低有效保持 N 拍后释放，再等 1 拍；
          3. 驱动/采样 clocking 块 cb_drv/cb_mon，skew 与 drv_skew/mon_skew 对齐；
          4. 运行期时间口径（timescale 1ns/1ps）由本文件声明，全平台统一。
        规格引用：
          - rules/tb.md（sim_top/interface 职责、时钟/复位/超时）
          - rules/env.md（pre-RTL 平台自测）
        用法（sim_top）：
          uvm_tb_clk_rst_if u_clk_rst_if();                 // 例化
          initial begin
              u_clk_rst_if.power_on_reset(3);               // 3 拍复位后释放
              // ... config_db set vif、run_test()
          end
        注意：本接口无端口；clk/rst_n 是接口内部信号，sim_top 直接引用 u_clk_rst_if.clk/rst_n。
#-----------------------------------------------------------------------------------------
=========================================FILE_HEADER====================================*/
`ifndef U_TB_CLK_RST_IF
`define U_TB_CLK_RST_IF

`include "uvm_tb_define.svh"
`timescale 1ns/1ps

interface uvm_tb_clk_rst_if;

    //====== 时序参数（唯一来源：宏在 uvm_tb_define.svh） ================
    // 用 localparam 而不是端口参数：virtual interface 类型无需带参数，config_db 类型稳定。
    localparam real CLK_PERIOD = `TB_CLK_PERIOD;   //时钟周期(ns)
    localparam real DRV_SKEW   = 0.1;              //驱动侧沿后偏移(ns)，与 cb_drv output skew 对齐
    localparam real MON_SKEW   = 0.1;              //采样侧沿后偏移(ns)，与 cb_mon input skew 对齐

    //====== 时钟复位信号（TB 内部信号，不对外端口） =====================
    logic clk   = 1'b0;    //时钟，唯一来源
    logic rst_n = 1'b0;    //复位，低有效

    // drv_skew/mon_skew 是给按信号直接驱动的历史代码看的只读镜像；
    // UVM 组件应统一走 cb_drv/cb_mon，不直接 #(drv_skew)。
    real drv_skew = DRV_SKEW;
    real mon_skew = MON_SKEW;
    int  reset_cycles = 3;    //默认复位保持拍数

    //====== clocking 块 ===============================================
    // 驱动侧：输出 skew 固定 0.1ns（沿后），与旧平台 drv_skew 口径一致。
    clocking cb_drv @(posedge clk);
        default input #1step output #0.1;
        input  rst_n;
    endclocking

    // 采样侧：只读，input skew 0.1ns（沿后），避开与 DUT 输出的同沿竞争。
    clocking cb_mon @(posedge clk);
        default input #0.1;
        input  rst_n;
    endclocking

    //====== 时钟生成（内嵌，唯一来源） =================================
    initial begin
        clk = 1'b0;
        forever #(CLK_PERIOD/2) clk = ~clk;
    end

    initial begin
        rst_n = 1'b0;
    end

    //====== 复位序列 ==================================================
    // 上电复位：低有效保持 cycles 拍，释放后再等 1 拍，保证 DUT 内部状态稳定。
    // 只在 sim_top 的 initial 里调用一次；用例需要中途复位时用 do_reset()。
    task automatic power_on_reset(int unsigned cycles = 0);
        int unsigned n;
        n = (cycles == 0) ? reset_cycles : cycles;
        rst_n = 1'b0;
        repeat (n) @(posedge clk);
        #(MON_SKEW);
        rst_n = 1'b1;
        @(posedge clk);
        #(MON_SKEW);
    endtask

    // 运行中复位：先保持再释放，供聚合用例/异常恢复用例按需调用。
    task automatic do_reset(int unsigned cycles = 0);
        power_on_reset(cycles);
    endtask

    // 等待复位释放：用例在开窗前统一调用，避免各自猜周期数。
    task automatic wait_reset_done();
        do begin
            @(posedge clk);
        end while (rst_n !== 1'b1);
        @(posedge clk);
    endtask

endinterface

`endif //U_TB_CLK_RST_IF
