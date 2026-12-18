# 覆盖率

> 作者：vick · 邮箱：ykun@yk9811.com

覆盖率是"验证做了什么"的证据，不是签核本身。分四类：**功能覆盖**（covergroup/coverpoint/cross，直接对应功能点）、**代码覆盖**（line/cond/fsm/tgl，由工具插桩）、**断言覆盖**（`cover property`）、**寄存器覆盖**（UVM 内建）。功能覆盖优先收敛，代码覆盖洞用于反向找漏测。停点：V9 建计划与模型，V14 收集/合并/归因/增强。产物：`cov_doc/{sys}_cov_plan.md`、`cov_doc/cov_map.yaml`、`testbench/{dut}/cov/`、`evidence/{sys}_cov_report.md`。模板见 `rules/templates/cov_plan.md`、`cov_report.md`。

## cov_map.yaml 是唯一机器源

功能点 → bin 的映射只写在 `cov_doc/cov_map.yaml`，人读计划与报告由它核对，不另立一套表。

```yaml
schema: 1
dut: <dut>
features:
  - feature: VP-<MOD>-001          # 功能点 ID
    bins: [cg_basic.cp_len.lo, cg_basic.cp_len.hi]
groups:
  - name: cg_basic
    file: testbench/<dut>/cov/<dut>_tb_cov.svh
    sample_from: m_env.m_mon.mon_ap   # 必须来自 monitor，不得来自 driver
    points:
      - name: cp_len
        bins: {lo: "[1:8]", mid: "[9:32]", hi: "[33:64]"}
      - name: cx_mode_len
        cross: [cp_mode, cp_len]
        bins: {"WRITE x lo": 1, "READ x hi": 1}
```

- 每个功能点至少一个 bin（`CP1`）；每个 group/point 在覆盖率源码里能找到 `covergroup <name>` 与对应 bin（`CP4`）；`sample_from` 必须是 monitor 路径（driver 路径阻断）。
- bin 名与 `case_plan` 的"覆盖 bin"列一致；bin 的语义写"什么场景/取值算命中"，不写"多跑几次就有了"。
- covergroup 用 `TB_COV_EN` 宏隔离（`CP2`）：未启用时编译行为与没有覆盖率模型一致；运行期用 `m_en` 选择是否采样。

## 覆盖目标

- 功能覆盖目标：默认 100%（功能点/bin 闭合或逐 bin 归因 + 豁免 D 号）。按风险分级时高风险必须闭合，低风险可归因豁免，但豁免要到期里程碑。
- 代码覆盖四项默认 line 80 / cond 70 / fsm 80 / tgl 60，来源顺序：框架默认 → 剖面 `coverage_defaults` → 子系统 `testbench/cov_gate.txt`；**只能上调**。
- 断言覆盖：每条关键断言有 companion `cover`，cover 命中率进报告（防"断言从没触发"）。
- 寄存器覆盖：按 `rules/ral.md` 选择字段，单列统计，不混进功能覆盖。
- 阈值/目标的数值不在文档手算：生效值来自工具与 `coverage` 运行记录；文档只写"目标值与来源"。

## covergroup 清单与采样

| 项 | 口径 |
|----|------|
| 采样来源 | monitor 的 analysis port；与 scoreboard 同窗口（`m_watch`），复位/排空期不采样 |
| 采样时机 | 输出事务采样；需要输入分布时在 monitor 对输入再采一次；内部状态用 SVA/白盒，只做覆盖不做比对 |
| 组名/点/交叉 | `cg_<feature>` / `cp_<field>` / `cx_<a>_<b>`，与 `cov_map.yaml`、`// COV-ID:` 锚点一致 |
| 多实例合并 | `type_option.merge_instances = 1`（多 agent 时）；不依赖厂商 UCIS API |
| 运行期输出 | `report_phase` 打 `COV_GROUP:<group>:<pct>`；每个登记 bin 另打 `COV_BIN <COV-ID> <bin> <hits>`，名称与 `cov_map.yaml` 完全一致，driver 聚合成 `checks.bin_hits` |

## 代码覆盖与合并

- 编译插桩、覆盖类型、DUT 纳入、TB 排除、用例归属、报告解析全部由剖面配置；框架只比较数值（`rules/sim.md`）。
- **merge**：多 test/多 seed 的覆盖率库合并成一次 `coverage` 运行记录，记录带 `merged_from[]`；`coverage` 闸门只认"绑定最近全量回归（`based_on_sim`）+ 已合并 + 新鲜"的记录（`CC4`）。
- 门级覆盖率单独统计（tgl/功能），不套用 RTL 门槛（`rules/gls.md`）。

## 未覆盖归因与补用例闭环

每条未覆盖项必须归类，不允许"未解释"：

| 类型 | 例子 | 处置 | 谁做 |
|------|------|------|------|
| 用例缺失 | 某功能点的上饱和场景没用例 | 补 sequence/test（基础用例回基础用例目录，增强/定向回相应迭代 IT） | `v_env`/`v_regress` |
| 约束缺失 | 某边界值随机不到（权重太低/范围过窄） | 调公共约束回 V5（并回 V2 约束清单），补定向用例 | `v_rand`/`v_env` |
| 平台缺陷 | monitor 背压时漏采、窗口提前关 | 修 monitor/窗口，按 L1 回修 | `v_env`/`v_refm` |
| RTL 不可达 | 保留编码/不可能分支 | 登记豁免（`COV` + D 号） | 主持者 |
| 工具伪覆盖 | 复位同步器 tgl 受 X 影响 | 登记豁免（理由 + D 号 + 到期） | 主持者 |
| 门级特有 | 优化后 tgl 消失 | 门级单独统计，不进 RTL 门槛 | `v_gls` |

闭环（每轮迭代）：补充用例规划 → 编写用例和局部约束 → 当前 active 用例集全量回归（`run sim --scenario sys --iteration IT-xxx`）→ 收集并累计合并覆盖率 → 功能/参数/交叉/代码覆盖归因 → 补用例、改约束或登记豁免 → 下一轮（`iteration record/close`）。新增 active 用例后旧全量不再算当前全量（运行记录带 `case_set` 摘要）。最后一个百分点靠定向/收紧约束，不靠多跑随机。新增用例必须回 case catalog/case_plan 登记并进追溯矩阵（生成物重渲染，不改基线指纹）。

## 中间收集与最终准出（coverage_mode）

`coverage` 闸门读停点的 `coverage_mode` 字段，不按停点号分支：

- **collect（中间收集）**：只查数据真实且非空、绑定本轮回归（`based_on_sim`）、输入摘要一致、逐 bin 归因章；**不查阈值**——中间迭代允许覆盖率低于最终阈值。
- **final（最终准出，V14 收口）**：在 collect 判据之上加——最终收集必须带 `--final` 标志（`CC5`）；代码四项与功能覆盖达阈值或有效豁免（`CC2`/`CC1`/`COV`）；最终 coverage 绑定最终全量回归。

## 豁免

- 豁免三件套：规则号（`COV` 或对应规则）+ 已入库裁决号 + 到期里程碑；缺一无效（`SIGN7`）。
- 豁免登记用 `waive` 命令（引用裁决号），报告逐条列出：bin/指标、当前值、目标、理由、D 号、到期；到期后重新评估。
- 阈值下调是红线动作（`cov_threshold_down`）：必须开发者点选入库后，才能由 `cov_gate.txt` 或豁免生效；无豁免的下调整体判 fail（`COV`）。

## 闸门

| 停点 | 闸门 | 规则 |
|------|------|------|
| V9 | `docs`、`covplan` | CP1 功能点无 bin；CP2 covergroup 未 `TB_COV_EN` 隔离；CP3 目标低于默认且无 D 号；CP4 bin 名与 case plan/cov_map 不一致 |
| V13（coverage_mode=collect） | `coverage` | 只查数据真实、绑定本轮回归、输入新鲜与逐 bin 归因，不按最终阈值判失败 |
| V14（coverage_mode=final） | `coverage` | CC1 功能覆盖未闭合且无归因；CC2 代码四项不达标/记录缺项；CC4 记录未绑定最终全量回归或不新鲜；CC5 最终收集未带 `--final`；CC6 功能/参数/交叉登记 bin 未命中且无豁免；`COV` 阈值豁免（下调必须 D 号） |

## 常见错误

- 功能覆盖模型测"信号值分布"，不测设计级场景
- `cov_map.yaml` 与 covergroup、case plan 三套 bin 名
- 采样点在 driver，统计的是"发出去的"不是"DUT 做的"
- 在复位期/排空期无条件采样，bin 被污染
- 覆盖率报告手算/手抄数字，不引合并记录
- 未覆盖项写"随机没跑到"就算归因
- 下调阈值不带 D 号，或豁免没有到期里程碑

## 交付前自检

1. 每个功能点至少一个 bin；`cov_map.yaml` 是唯一源，三处 bin 名一致
2. covergroup 由 `TB_COV_EN` 隔离，采样来自 monitor 且窗口正确
3. 目标与来源写清（框架默认/剖面/`cov_gate.txt`），只上调
4. V14 记录绑定最近全量回归、已合并、未过期；四项代码覆盖与功能覆盖齐
5. 未覆盖逐项归因，处置只有补用例/改约束/豁免；豁免带 `COV` + D 号 + 到期
6. V9 的 `vspec_review` 记录已登记；`gate <sys> --stop 9/14` 通过
