# agent 规格模板

> 作者：vick · 邮箱：ykun@yk9811.com

对应章节模型的 `agent_spec`（停点 V7 定稿，V2 初稿）。产物：`env_doc/{dut}_agent_spec.md`，一个 agent 一份。正文从第 2 章起，章节与顺序以 `framework/templates/chapters.yaml` 的 `agent_spec` 条目为准；平台总则是 `rules/tb.md`，交付前自检见 `rules/roles/v_env.md`。

## 2 职责与边界

- 负责哪组 DUT 端口（驱动/采样）、与哪些组件连接、在 env 中的位置。
- 不做什么：不持有 objection；不写 factory override；不自己造时钟/复位/超时；不直接操作 DUT 层次。
- 主动/被动模式；是否需要错误注入变体。

示例：`<dut>_tb_agent` 驱动 `i_*`、采样 `o_*`，只服务一个时钟域；不持有 objection。

## 3 接口与时钟域

| 项 | 内容 |
|----|------|
| vif 类型/路径 | `virtual <dut>_if`，config_db `"*"` → `dut_vif`（env `get(this,"")`） |
| 时钟/复位 | `clk`（`tb_clk_rst_if` 生成）、`rst_n` 低有效同步释放 |
| 采样沿/skew | `cb_mon`，`mon_skew` 见接口参数；避免与 DUT 同沿竞争 |
| 多时钟 | 单时钟；跨域交互由 DUT 负责 |

## 4 事务与序列

- item 字段分三类：激励（rand）、期望（refm 回填）、采集（monitor 回填）；字段语义/位宽/默认值。
- sequence 分层：item 层默认分布（`soft`）、sequence 层场景 `with`、test 层开关/factory override。
- 每拍事务还是多拍事务、是否允许 padding/背压。

| 字段 | 类别 | 类型 | 语义 |
|------|------|------|------|
| m_len | 激励 | bit[7:0] | 包长 1–64 |
| m_data[] | 激励 | bit[31:0] 队列 | 数据，长度 = m_len |
| m_exp_data[] | 期望 | bit[31:0] 队列 | refm 回填 |
| m_out_data[] | 采集 | bit[31:0] 队列 | monitor 回填 |

## 5 驱动时序

- 每拍/每 N 拍、valid/ready 握手、背压、idle 填充；与规格书节拍一致，写 `// SPEC:` 锚点。
- 驱动顺序：driver 先广播已驱动事务给 refm，再交给 DUT；`start_item/finish_item` 显式写法。
- 复位后第一拍行为、非法配置时驱动行为。

示例：valid 拉高后数据保持到 ready；背压时不再发新包；空闲时 valid=0、data 保持。

## 6 监视采样点

- `cb_mon` 采样；采样窗口（复位/排空不采）、`m_watch`/`m_cmp_start` 标记；与 scoreboard 同窗口。
- 输出事务组成：哪些端口/字段进 item；缺失/多余事务如何标记。
- 输入分布需要时，在 monitor 对输入再采一次（不在 sequence 里采）。

## 7 配置参数

| 参数 | 类型 | 默认 | 合法域 | 来源 | 说明 |
|------|------|------|--------|------|------|
| m_len_max | int | 64 | 1–64 | spec §4 | 约束上限 |
| m_err_rate_pct | int | 0 | 0–100 | 用例规划 | 错误注入比例 |
| m_bp_en | bit | 0 | 0/1 | env_arch §5 | 背压场景开关 |

写作要点：参数只写在一份 `*_tb_cfg.svh`；配置轴与 env_arch 对应；不写死 seed。

## 8 错误注入

| 注入点 | 方式 | 期望响应 | 对应功能点/用例 |
|--------|------|----------|------------------|
| i_data | 错误 item 子类（factory override 在 test） | DUT 报错/饱和/拒绝 | VP-<MOD>-003 / CASE-<MOD>-003 |
| 握手 | 提前撤 valid | SVA 报错 | VP-<MOD>-007 |
| 配置 | 写非法寄存器值 | 配置拒绝、状态保持 | VP-<MOD>-011 |

写作要点：错误注入方式在 test 层使用（factory override/错误 sequence），agent 只提供能力；期望响应写具体。

## 9 覆盖点

| COV-ID | 类型 | 采样来源 | bin | 对应功能点 |
|--------|------|----------|-----|------------|
| CG_<FEATURE>.cp_<name> | coverpoint | `m_mon.mon_ap` | lo/mid/hi | VP-<MOD>-001 |
| CG_<FEATURE>.cx_<a>_<b> | cross | `m_mon.mon_ap` | 4 bins | VP-<MOD>-002 |

写作要点：与 `cov_map.yaml`、`// COV-ID:` 锚点一致；采样只来自 monitor。

## 10 组件连接

| 源 | 目标 | 端口/export | 说明 |
|----|------|-------------|------|
| driver | refm | `drv_ap` → `in_imp` | 已驱动事务广播 |
| monitor | scoreboard | `mon_ap` → `act_fifo` | 实际事务 |
| monitor | cov | `mon_ap` → `analysis_export` | 覆盖率采样 |
| sequencer | driver | `seq_item_port` | 激励流 |

写作要点：与 `env_arch` §4 连接表一致；连接在 `connect_phase`；predictor 连接见 `ral_spec`。
