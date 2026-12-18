# scoreboard 规格模板

> 作者：vick · 邮箱：ykun@yk9811.com

对应章节模型的 `scb_spec`（停点 V8）。产物：`env_doc/{dut}_scb_spec.md`。正文从第 2 章起，章节与顺序以 `framework/templates/chapters.yaml` 的 `scb_spec` 条目为准；规则见 `rules/refm.md`，交付前自检见 `rules/roles/v_refm.md`。**三条件必须逐条写到：输出比对、断言通过、无超时（`VG4`）。**

## 2 比对通道

- 期望通道：refm 输出 → `exp_fifo`；实际通道：monitor → `act_fifo`；按事务顺序配对。
- 通道的 analysis port/export 连接；多 agent/多通道时的配对键（事务 ID/序号）。
- 一次比对都没有判 FAIL；比对次数计入汇总。

示例：

| 通道 | 来源 | 类型 | 配对键 | 说明 |
|------|------|------|--------|------|
| 期望 | `m_refm.out_ap` | `<dut>_item` | 事务序号 | 已驱动事务算期望 |
| 实际 | `m_mon.mon_ap` | `<dut>_item` | 事务序号 | 输出采样 |

## 3 期望获取路径

- 期望由 refm `compute()` 生成还是 golden 文件给出；`refm_mode` 与兜底 oracle。
- 期望的时序对齐：driver 已驱动事务广播 → refm 算期望；不读 DUT 输出当期望。
- 期望缺失/多余时的处理（超时/报错/计数）。

## 4 比对时机与容差

- 输出比对：`m_watch` 窗口内事务逐字段比较；控制信号（valid/ready）精确；数据按 `GOLDEN_TOL`（`fx tol` 输出）比较，先按定点位宽截取。
- 断言通过：断言失败计入 scoreboard 计数或 `uvm_error`，与数据比对统一汇总；不另算一套通过。
- 无超时：期望/实际队列排空检查；残留/缺失在 `check_phase` 判 FAIL；超时判 FAIL。
- 首错格式：CHECK-ID、事务序号、期望、实际、差值、seed；只记第一条，避免刷屏。

示例：`TB_ERROR CHECK-ID=CK-001 seq=17 exp=0x1234 act=0x1235 diff=1 tol=2`。

## 5 统计与汇总

- 统一计数：total/pass/fail/UVM_ERROR；只在 `report_phase` 打一行 `RESULT : PASS/FAIL`。
- `Total checks > 0` 且 `fail==0` 且 `UVM_ERROR==0` 才 PASS；失败摘要 `UVM_LOW` 可见。
- 聚合 test 按用例分段计数（每用例清零或按用例统计）。

## 6 复位与排空

- 复位清计数、清队列、清窗口；复位后重新开始配对。
- 排空：用例结束等 refm/scb 消化；`phase_ready_to_end`；排空超时判 FAIL。
- 聚合 test 每用例前复位、重下发配置、RAL reset。

## 7 不一致记录与复现

- 首错写进日志（CHECK-ID/期望/实际/差值/seed/事务序号），并可由 case record 定位。
- 复现：`cases/<case_id>.json` + replay 同 seed 同错；不复现归 tb race/环境问题。
- 不一致计数与归因（rtl/refm/env/tb/golden）写进调试事项，不改期望绕开。

## 8 豁免

- 豁免项：CHECK-ID/功能点、规则号、D 号、到期、理由、残余风险。
- 无 D 号的豁免无效；不得通过"改软容差/删检查"代替豁免。
- 豁免逐条列进 `cov_report`/签核的"缺陷与豁免"章。
