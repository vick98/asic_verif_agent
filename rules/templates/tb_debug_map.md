# 平台代码说明书/调试地图模板

> 作者：vick · 邮箱：ykun@yk9811.com

对应章节模型的 `tb_debug_map`（停点 V11 定稿）。产物：`debug_doc/{sys}_tb_debug_map.md`，由 `v_env` 维护、`v_regress` 在 V11 定稿。正文从第 2 章起，章节与顺序以 `framework/templates/chapters.yaml` 的 `tb_debug_map` 条目为准；质量要求见 `rules/tb.md`，`debugmap` 闸门（DM1–DM6）按本文件与代码锚点机械核对。**它是平台代码的"说明书"：回答"这段代码对应哪条规格、失败时先看哪个信号/日志/用例、异常归谁"。**

## 2 平台总览

- component 层次：`sim_top → env → agent(driver/sequencer/monitor) / refm / scoreboard / cov`；数据流（driver→DUT→monitor→scb/refm/cov）。
- 时钟复位与超时、phase/objection 落点、config_db 路径、`.f` 编译顺序。
- 平台目录与文件清单（每份源文件一行，DM1 要求全覆盖）。

示例：`testbench/<dut>/` 下 if/pkg/sim_top/.f + comp 6 + seq 4 + tc + cov + stub；数据流 `drv_ap → refm → exp_fifo`、`mon_ap → act_fifo/cov`。

## 3 组件说明书

表头列固定为 `组件 | 规格章节 | 文件 | 类名 | 职责 | 关键成员 | config_db 路径 | 时钟域 | owner`（与 `chapters.yaml` 的 `columns:` 一致）。

| 组件 | 规格章节 | 文件 | 类名 | 职责 | 关键成员 | config_db 路径 | 时钟域 | owner |
|------|----------|------|------|------|----------|----------------|--------|-------|
| agent | env_arch §3 | `comp/<dut>_tb_agent.svh` | `<dut>_tb_agent` | 驱动/采样封装 | `m_driver`/`m_monitor`/`m_sequencer` | `m_env.m_agent.*` | clk | v_env |
| driver | agent_spec §5 | `comp/<dut>_tb_driver.svh` | `<dut>_tb_driver` | 驱动 DUT 输入并广播 | `drv_ap` | `dut_vif` | clk | v_env |
| monitor | agent_spec §6 | `comp/<dut>_tb_monitor.svh` | `<dut>_tb_monitor` | 采样输出/输入 | `mon_ap`、`m_watch` | `dut_vif` | clk | v_env |
| refm | refm_spec §2 | `comp/<dut>_tb_refm.svh` | `<dut>_tb_refm` | 纯函数算期望 | `in_imp`/`out_ap` | — | 事务 | v_refm |
| scoreboard | scb_spec §2 | `comp/<dut>_tb_scoreboard.svh` | `<dut>_tb_scoreboard` | 期望/实际比对 | `exp_fifo`/`act_fifo` | — | 事务 | v_refm |
| env | env_arch §3 | `comp/<dut>_tb_env.svh` | `<dut>_tb_env` | 容器与连接 | `m_agent`/`m_refm`/`m_scb` | — | — | v_env |
| cov | cov_plan §4 | `cov/<dut>_tb_cov.svh` | `<dut>_tb_cov_collector` | 覆盖率采样 | `m_cg_*` | `m_env.m_cov` | clk | v_cov |
| RAL | ral_spec §6 | `ral/<dut>_reg_pkg.sv` | `<dut>_reg_block` | 寄存器模型 | `m_map`/`m_predictor` | `m_reg_model` | — | v_ral |

写作要点：每份平台源文件至少一行；文件路径真实存在（DM3）；config_db 路径与代码一致。

## 4 检查器与比对节点

表头列固定为 `CHECK-ID | 功能点 | 期望来源 | 实际来源 | 比对时机 | 容差 | 首次错误格式 | 常见误报`（与 `chapters.yaml` 的 `columns:` 一致）。

| CHECK-ID | 功能点 | 期望来源 | 实际来源 | 比对时机 | 容差 | 首次错误格式 | 常见误报 |
|----------|--------|----------|----------|----------|------|--------------|----------|
| CK-001 | VP-<MOD>-001 | refm `compute()` | monitor `mon_ap` | 输出事务，m_watch | 数据 GOLDEN_TOL、控制精确 | `CHECK-ID/seq/exp/act/diff/seed` | 背压窗口错位 |
| CK-002 | VP-<MOD>-002 | golden 文件 | monitor | 每拍输出 | ±GOLDEN_TOL | 期望/实际/差值 | 数据文件未登记 |
| CK-003 | VP-<MOD>-003 | SVA-03 | 断言 | 配置写后 1 拍 | 精确 | 断言 ID/层次/时间 | 复位期误报 |

写作要点：CHECK-ID 与代码 `// CHECK-ID:` 锚点双向一致（DM2）；常见误报写清，调试时先排除。

## 5 用例与激励

| CASE-ID | 功能点 | test 类 | sequence | 配置 | 约束 ID | 覆盖 bin | seed 策略 |
|---------|--------|---------|----------|------|---------|----------|-----------|
| CASE-<MOD>-001 | VP-<MOD>-001 | `<dut>_<case>_test` | `<dut>_seq_basic` | 默认 | R001 | cg_<feature>.cp_<name>.* | 3 seed 进签核 |
| CASE-<MOD>-002 | VP-<MOD>-002 | `<dut>_<case>_test` | `<dut>_seq_sat` | WIDTH=8 | R003 | cg_<feature>.cx_<a>_<b> | 1 seed |

写作要点：每用例一行；test/sequence 文件真实存在；seed 只经运行参数。

## 6 参考模型与 C 模型

- 算法节点 → refm 函数 → 拍数/valid → 定点/容差 → C 模型 DPI → 校准向量；与 `refm_spec`/`refm_contract` 章节互指。
- 调试入口：refm 期望与 DUT 输出不一致时先看哪、如何复算（`fx`/golden）。

## 7 寄存器与配置

| 寄存器/字段 | 规格章节 | 前门/后门 | config_db knob | 默认值/合法域 |
|-------------|----------|-----------|----------------|----------------|
| CTRL.mode | spec §6 | 前门/后门 | `m_cfg.m_mode` | 00/01/10 |
| CTRL.len | spec §6 | 前门 | `m_cfg.m_len_max` | 1–64 |

写作要点：与 `ral_spec` 一致；后门路径可用性标注；配置 knob 与配置轴对应。

## 8 覆盖率与断言

- 功能点 → coverpoint/cross → bin → 采样时机；assert/cover 配对与触发条件。
- 与 `cov_map.yaml`、`assert_spec` 一致；覆盖率洞时先看这里再改模型。

## 9 调试入口与分诊树

```text
RESULT FAIL / 首条 TB_ERROR / 断言失败 / 超时 / 覆盖率洞
  → ① 日志：RESULT、[SCOREBOARD SUMMARY]、[CASE_END]、首错、seed
  → ② case record：cases/<case_id>.json
  → ③ case replay：同 seed/配置复现；不复现 → tb
  → ④ 波形/查询：dbg signals → dbg wave / dbg extract / dbg npi trace
  → ⑤ 对照本文件 CHECK-ID 行与规格章节
  → ⑥ 归属八类：rtl | refm | env | tb | spec | constraint | golden | vplan
  → ⑦ 开调试事项（item --side）→ L0–L3 回修 → 重跑 → 更新本文件
```

**归属八类各自给入口与证据落点（DM5 要求八类都在本文出现）**：

| 归属 | 先看 | 命令/证据 |
|------|------|-----------|
| rtl | 期望 vs 实际、规格拍数 | `dbg extract`、`cases/`、走 V2D 反馈包 |
| refm | refm 同激励复算、oracle 矩阵 | `fx`、golden、refm 闸门（核 `model_manifest.json`） |
| env | vif/config_db、连接、复位/phase | 拓扑打印、`config_db` get 日志 |
| tb | 激励时序、用例期望、race | `dbg wave`、replay 是否复现 |
| spec | 规格矛盾/缺参数 | 交付包章节，走 V2D 反馈 |
| constraint | 分布过紧/非法组合 | `rand_spec` 对账表、覆盖 bin 命中 |
| golden | 数据过期/格式 | `golden` 登记、生成脚本摘要 |
| vplan | 功能点漏/覆盖 bin 错 | `trace_matrix`、`cov_map.yaml` |

## 10 已知限制与坑

- 已知 race、模型假设、仿真器差异、门级不可观测点、不能解释的 X/时序。
- 每条写：现象、影响范围、规避方式、是否已登记裁决/豁免。

## 11 变更记录

| 日期 | 平台改动 | 影响组件/CHECK-ID | 同步产物 |
|------|----------|-------------------|----------|
| <日期> | 新增背压 sequence | CK-004、CASE-<MOD>-007 | agent_spec §5、case_plan |
| <日期> | 修 monitor 采样窗口 | CK-001 | scb_spec §4、cov_plan §4 |

写作要点：平台代码改动必须同步本文件；本文件晚于所有平台源文件（DM6）；锚点（FILE_HEADER/SPEC/CHECK-ID/CASE-ID/RAND-ID/COV-ID/DBG）与代码双向一致（DM2）。
