# 断言规格模板

> 作者：vick · 邮箱：ykun@yk9811.com

对应章节模型的 `assert_spec`（停点 V8）。产物：`env_doc/{sys}_assert_spec.md`。正文从第 2 章起，章节与顺序以 `framework/templates/chapters.yaml` 的 `assert_spec` 条目为准；规则见 `rules/refm.md` 与 `rules/tb.md`，交付前自检见 `rules/roles/v_refm.md`。**必须写到 `disable iff` 复位门控与 companion `cover`（`VG5`）。**

## 2 断言清单

| 断言 ID | 属性（自然语言） | 时钟/复位 | 层次/bind 落点 | 级别 | 功能点 |
|---------|------------------|-----------|----------------|------|--------|
| SVA-01 | valid 拉高后 ready 前数据保持 | clk / `disable iff (!rst_n)` | `<dut>_if` `cb_mon` | L1 协议 | VP-<MOD>-001 |
| SVA-02 | 复位释放后输出无 X | clk / 同上 | `<dut>` 输出 | L1 | VP-<MOD>-002 |
| SVA-03 | 配置非法时状态保持 | clk / 同上 | 配置模块 | L3 平台 | VP-<MOD>-003 |

写作要点：断言 ID 与代码锚点一致；每条写属性、时钟/复位、落点、级别（L1 协议/L2 模块内/L3 平台自检）；不用绝对时间（`##[1:100]` 可以，`#100` 不行）。

## 3 bind 落点

- `<dut>_tb_sva.sv` 是独立编译单元，`bind` 语句不放在 package 里；`.f` 里排在 DUT 之后、`sim_top` 之前。
- bind 端口与 DUT 端口一一对应；L2 RTL 内建断言用剖面开关打开。
- 门级断言由剖面 `assert_en` 控制；SDF 反标后"同拍"断言可能误报，失败处置见 §6。

## 4 cover 配套

| 断言 ID | companion cover | 采样 | 目的 |
|---------|-----------------|------|------|
| SVA-01 | `cover property(p_data_stable)` | `cb_mon` | 防"断言从未触发"的空过 |
| SVA-02 | `cover property(p_no_x)` | 输出采样 | 证明窗口被激活 |

写作要点：每条关键 `assert` 必须有 companion `cover`；cover 命中情况进覆盖率报告与 `cov_report`。

## 5 与功能点映射

| 功能点 | 断言 | 说明 |
|--------|------|------|
| VP-<MOD>-001 | SVA-01 | 握手保持是主检查之一 |
| VP-<MOD>-002 | SVA-02 | 输出无 X |
| VP-<MOD>-007 | SVA-04 | 背压时 valid 不丢 |

写作要点：每个功能点至少有一个 oracle；断言是 oracle 之一时在 `vplan` 的"通过准则"列写明。

## 6 失败处置

- 断言失败计入 scoreboard 计数或 `uvm_error`，不能只 `$display`；失败摘要 `UVM_LOW` 可见。
- 首错信息含断言 ID、层次、期望/实际、seed；归入调试事项（`item --side`）。
- 门级误报的处置：先查采样 skew/时序检查开关，再决定是否按豁免登记（不可直接关断言）。
- 断言豁免必须带规则号 + D 号 + 到期；不得删除断言换通过。
