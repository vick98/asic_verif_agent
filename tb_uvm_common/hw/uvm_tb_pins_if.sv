/*========================================FILE_HEADER=====================================
# Filename: hw/uvm_tb_pins_if.sv
# 维护角色: 框架维护者（tb_uvm_common 独占；DUT 平台只例化不修改）
# 作者：vick
# 邮箱：ykun@yk9811.com
# 是否可综合：否
#-----------------------------------------------------------------------------------------
# VERSION      DATE           AUTHOR           DESCRIPTION
#   1.0     2026-11-06        uvm-gen-writer   initial：事件式电平/脉冲接口（W5，借鉴 uvmdvgen pins_if）
#
#-----------------------------------------------------------------------------------------
# Description:
        事件式电平/脉冲公共接口（uvm_tb_pins_if）：中断向量、alert、事件/脉冲类辅助端口的
        统一采样与驱动出口，与具体 DUT 无关。
        提供（驱动与采样分离）：
          1. 驱动 API（TB 驱动 DUT 输入方向事件束）：drive()/drive_pin()/release_pins()/release_pin()；
          2. 采样 API（TB 读 DUT 输出方向事件束）：sample()/sample_pin()；
          3. 事件 API：wait_change()（任一 pin 变化）、wait_level()（等到指定电平）、
             wait_pulse()（等到一次完整脉冲）；
          4. pins 是 inout wire：DUT 输出经外部连线/镜像接入，TB 侧未使能驱动时保持三态，
             不与 DUT 驱动竞争。
        规格引用：
          - rules/tb.md（sim_top/interface 职责；辅助事件端口的事件式采样/驱动接口）
        使用方式：
          // sim_top：DUT 输出方向（采样）
          wire [7:0] intr_vec_pins_ev;
          assign intr_vec_pins_ev = u_dut_if.intr_vec;      //从 DUT 接口镜像（只读）
          uvm_tb_pins_if#(8) u_pins_intr_vec (.pins(intr_vec_pins_ev));
          uvm_config_db#(virtual uvm_tb_pins_if#(8))::set(null, "*", "pins_intr_vec_vif", u_pins_intr_vec);
          // 组件/用例：等一次中断脉冲
          `TB_INTR_WAIT_PULSE(m_pins_vif, 0)
        注意：
          - 使用宏集中在 uvm_tb_define.svh（TB_PINS_* / TB_INTR_* / TB_ALERT_*）；
          - tbgen 只对「DUT 输出方向」的已识别事件端口自动例化本接口（保守识别，见
            framework/tbgen.py find_aux_pins）；TB 驱动方向的事件束按上面形状手写。
#-----------------------------------------------------------------------------------------
=========================================FILE_HEADER====================================*/
`ifndef U_TB_PINS_IF
`define U_TB_PINS_IF

`timescale 1ns/1ps

interface uvm_tb_pins_if #(
    parameter int unsigned WIDTH = 1
) (
    inout wire [WIDTH-1:0] pins
);

    //====== 驱动/采样分离：TB 侧内部值与使能 ==========================================
    logic [WIDTH-1:0] pins_o  = '0;    //TB 待驱动值（oe 使能后生效）
    bit   [WIDTH-1:0] pins_oe = '0;    //驱动使能：默认全 0（三态，只采样，不与 DUT 竞争）

    //====== 驱动 API（TB 驱动 DUT 输入方向事件束；自动例化不使用） =====================
    function automatic void drive(logic [WIDTH-1:0] val);
        pins_o  = val;
        pins_oe = {WIDTH{1'b1}};
    endfunction

    function automatic void drive_pin(int unsigned idx, logic val);
        if (idx < WIDTH) begin
            pins_oe[idx] = 1'b1;
            pins_o[idx]  = val;
        end
        else begin
            $display("ERROR: %0t - [TB_PINS] drive_pin idx=%0d 超出位宽 %0d", $time, idx, WIDTH);
        end
    endfunction

    function automatic void release_pins();
        pins_oe = '0;    //全部回到三态（采样态）
    endfunction

    function automatic void release_pin(int unsigned idx);
        if (idx < WIDTH) begin
            pins_oe[idx] = 1'b0;
        end
        else begin
            $display("ERROR: %0t - [TB_PINS] release_pin idx=%0d 超出位宽 %0d", $time, idx, WIDTH);
        end
    endfunction

    //====== 采样 API（TB 读 DUT 输出方向事件束） ======================================
    function automatic logic [WIDTH-1:0] sample();
        return pins;
    endfunction

    // 越界返回 X（显式暴露而不是静默 0，避免假绿）。
    function automatic logic sample_pin(int unsigned idx);
        if (idx < WIDTH) begin
            return pins[idx];
        end
        $display("ERROR: %0t - [TB_PINS] sample_pin idx=%0d 超出位宽 %0d", $time, idx, WIDTH);
        return 1'bx;
    endfunction

    //====== 事件 API ==================================================================
    event ev_change;    //任一 pin 电平变化
    always @(pins) begin
        ->ev_change;
    end

    // 等下一次任一 pin 变化（事件式）。
    task automatic wait_change();
        @ev_change;
    endtask

    // 等指定 pin 到期望电平（=== 比较；已在期望电平则立即返回）。
    task automatic wait_level(int unsigned idx, logic val);
        if (idx >= WIDTH) begin
            $display("ERROR: %0t - [TB_PINS] wait_level idx=%0d 超出位宽 %0d", $time, idx, WIDTH);
            return;
        end
        while (pins[idx] !== val) begin
            @(pins);
        end
    endtask

    // 等一次完整脉冲：先等回到无效电平，再等有效→无效（active 指有效电平，默认高有效）。
    task automatic wait_pulse(int unsigned idx = 0, logic active = 1'b1);
        wait_level(idx, ~active);
        wait_level(idx, active);
        wait_level(idx, ~active);
    endtask

    //====== 三态驱动（oe=1 强驱动，oe=0 让出总线给 DUT） ==============================
    for (genvar gi = 0; gi < WIDTH; gi++) begin : gen_tri_pin
        assign pins[gi] = pins_oe[gi] ? pins_o[gi] : 1'bz;
    end

endinterface

`endif //U_TB_PINS_IF
