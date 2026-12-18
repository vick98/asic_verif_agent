# 覆盖率计划模板

> 作者：vick · 邮箱：ykun@yk9811.com

对应章节模型的 `cov_plan`（停点 V9）。产物：`cov_doc/{sys}_cov_plan.md`，机器源 `cov_doc/cov_map.yaml`，模型在 `testbench/{dut}/cov/`。正文从第 2 章起，章节与顺序以 `framework/templates/chapters.yaml` 的 `cov_plan` 条目为准；规则见 `rules/cov.md`，交付前自检见 `rules/roles/v_cov.md`。

## 2 覆盖目标

| 覆盖类 | 目标 | 分级/豁免 | 来源 |
|--------|------|-----------|------|
| 功能覆盖 | 100%（闭合或逐 bin 归因） | 高风险必须闭合；低风险可豁免（D 号） | vplan §3 风险列 |
| 代码覆盖 | line 80 / cond 70 / fsm 80 / tgl 60 | 只上调；下调需 D 号 | 框架默认/剖面/`cov_gate.txt` |
| 断言覆盖 | 关键断言 cover 命中 | 未命中给理由 | assert_spec |
| 寄存器覆盖 | 按字段开启 | 关闭需理由 | ral_spec §7 |

写作要点：目标按功能点/风险分级，不写"越高越好"；生效阈值来源按框架默认→剖面→`cov_gate.txt`，只上调；数值不手算。

## 3 功能点与 bin 映射

- 与 `cov_map.yaml` 同源：每功能点至少一个 bin，bin 名与 `case_plan` 的"覆盖 bin"列一致（`CP1`/`CP4`）。
- 场景类覆盖（配置/模式/交互/背压）优先于信号值分布；交叉要有验证意义。

| 功能点 | 覆盖 bin | 场景/取值 | 用例 |
|--------|----------|-----------|------|
| VP-<MOD>-001 | cg_<feature>.cp_len.lo/mid/hi | 短/中/长包 | CASE-<MOD>-001…003 |
| VP-<MOD>-002 | cg_<feature>.cx_mode_len.* | 模式×长度交叉 | CASE-<MOD>-004 |
| VP-<MOD>-003 | cg_<feature>.cp_<name>.err | 非法配置 | CASE-<MOD>-003 |

## 4 covergroup 清单

| COV-ID | 类型 | 采样来源 | 文件 | bin | 对应功能点 |
|--------|------|----------|------|-----|------------|
| CG_<FEATURE>.cp_<name> | coverpoint | `m_mon.mon_ap` | `cov/<dut>_tb_cov.svh` | lo/mid/hi | VP-<MOD>-001 |
| CG_<FEATURE>.cx_<a>_<b> | cross | `m_mon.mon_ap` | 同上 | 4 bins | VP-<MOD>-002 |

写作要点：covergroup 用 `TB_COV_EN` 隔离（`CP2`）；采样只来自 monitor、窗口受 `m_watch` 控制；组名/point/cross 命名与 `// COV-ID:` 锚点、`cov_map.yaml` 一致。

## 5 代码覆盖与合并

- 编译插桩/覆盖类型/DUT 纳入/TB 排除由剖面配置；框架只比较数值。
- 合并：多 test/多 seed 的覆盖率库合并成一次记录，带 `merged_from[]`；记录绑定最近全量回归。
- 门级覆盖率单独统计（tgl/功能），不套 RTL 门槛。

## 6 收集命令

- 统一用 `run coverage --sys <sys>`（必要时 `--detach`）；命令模板写清参数含义，不写厂商字面量。
- 运行记录字段：line/cond/fsm/tgl/func、`merged_from`、`based_on_sim`、工具版本。
- 报告格式由剖面解析，框架只比较数值。

## 7 豁免

- 逐条列：bin/指标、规则号（`COV`）、D 号、到期里程碑、理由、残余风险。
- 无 D 号的豁免无效；阈值下调是红线动作，只能由 `cov_threshold_down` 入库后生效。
- 豁免清单与 `cov_report`、签核的"缺陷与豁免"章一致。

## 8 与回归联动

- 迭代闭环（方案 §9.2）：V13/V14 每轮 IT：当前 active 集回归 → 收集/合并（collect；最终用 --final）→ 未覆盖归因（用例缺失/约束缺失/平台缺陷/不可达/伪覆盖/门级特有）→ 补增强/定向用例回相应迭代、改公共约束回 V5 → 下一轮；逐 bin 明细按 driver 协议 `COV_BIN <COV-ID> <bin> <hits>` 进运行记录 `checks.bin_hits`。
- 新增用例必须回 `case_plan` 与追溯矩阵登记；覆盖 bin 变化同步 `cov_map.yaml`。
- 趋势：每轮记录 line/cond/fsm/tgl/func 与新增未覆盖 bin 数，防回退。
