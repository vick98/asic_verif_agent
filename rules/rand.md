# 随机约束

> 作者：vick · 邮箱：ykun@yk9811.com

随机约束分两段：**V5 输入与确认**（开发者确认取值/分布/非法组合，落 `vplan_doc/{sys}_rand_input.md`）与 **V6 实现**（代码 + 对账文档，`testbench/{dut}/rand/` + `vplan_doc/{sys}_rand_spec.md`）。两段都由 `v_rand` 写；V5 是决策节点，确认动作走 `constraint_confirm` 点选入库，**没有确认记录的 V5 不得送审**。模板见 `rules/templates/rand_input.md`、`rand_spec.md`。

## 约束分层

| 层 | 放什么 | 落点 | 谁能改 |
|----|--------|------|--------|
| item 层 | 字段物理合法性、默认分布（`soft`） | `<dut>_tb_item.svh` | `v_rand`（字段本身归 `v_env`，约束归 `v_rand`） |
| sequence 层 | 场景约束（`with` 覆盖默认分布）、节奏 | `seq/` | `v_env` |
| test 层 | 用例级放宽/收紧、错误注入比例、factory override | `tc/` | `v_env` |
| cfg 层 | 运行期开关（`len_max`、`err_rate`、`bp_en`），不是约束本身 | `<dut>_tb_cfg.svh` | `v_env` + 用例覆盖 |

纪律：下层不写死上层；`soft` 只用于 item 层默认倾向；约束名 = 文档 ID（`c_<field>_<intent>` ↔ `R-ID`）；test 层只改比例/开关，不改合法域，非法域用错误注入子类表达。禁止在 item 的 `constraint` 里读外部 cfg（结果随调用时机变化、不可复现），场景放 sequence 的 `with`。

## V5 输入与确认

`vplan_doc/{sys}_rand_input.md` 章节：随机化对象、配置参数、约束清单、非法组合、分布与权重、种子策略、待确认与裁决。

- **随机化对象**：item/sequence/cfg 里哪些字段是 `rand`/`randc`，哪些是派生/固定值；对象与 handler 的对应关系。
- **配置参数**：`参数名 | 类型/位宽 | 范围 | 默认 | 分布 | 非法值 | 来源（交付包章节/D 号）`。
- **约束清单**：`R-ID | 对象 | 语义（自然语言） | 理由 | 来源`。每条 R-ID 后续在 V6 代码里必须有 `// RAND-ID: R001` 锚点。
- **非法组合**：设计明确不允许的字段组合逐条列出，以及"随机化必须避开、命中即报错"的处理（`constraint` 排除或 `illegal_bins`）。设计无非法组合时明确写"无非法组合"（`VR6` 要求表非空或写明"无"）。
- **分布与权重**：`dist` 的权重、`solve…before` 的顺序、边界是否加权；给理由（为什么边界比例高/低），不写"均匀随机"了事。
- **种子策略**：每用例 seed 数、是否进签核回归、失败 seed 是否归档、`randc` 的周期语义是否被利用（注意跨对象共享的 `randc` 状态）。
- **待确认与裁决（确认表）**：`待确认值 | 候选 | 点选结果 | D 号 | 确认人 | 日期`。每行必须有已入库方向/数值裁决（D 号）或 `problem defer`；确认动作走 `constraint_confirm`（决策动作），点选即入库。确认记录绑定当前 `rand_input.md` 摘要：文档改过要重新确认。

## V6 实现

`testbench/{dut}/rand/{dut}_tb_rand_pkg.svh` + `vplan_doc/{sys}_rand_spec.md`。

### 代码侧

- 每个 constraint 块前写 `// RAND-ID: R001`；约束名 `c_<field>_<intent>`，同 `R-ID` 一一对应。
- `randomize()` 的返回值**必须检查**：`if (!req.randomize()) \`uvm_fatal("RAND", "...")`；`randomize() with {...}` 与显式 `start_item/finish_item` 配合，不用 `uvm_do*` 宏。
- seed 只从运行参数来（`+SEED=`/剖面参数），**禁止写死**；`$urandom`/`randcase` 选场景属不可复现写法，不用。
- `rand_mode`/`constraint_mode` 只在 test 的 `build_phase`/`start_of_simulation_phase` 一次性设定并打印，不在 `body()` 中途开关（状态泄漏会让同 seed 两次结果不同）。
- 不把约束写成定向值：定向场景由 sequence/test 的 `with` 覆盖，item 约束保留合法域。
- 约束包独立于 `<dut>_tb_pkg` 或由它 include，编译顺序写进 `.f`；覆盖 DB 的随机化类不放在覆盖率文件里。

### 对账表

`rand_spec.md` 的"对账表"列固定为 `R-ID | 代码符号 | 输入表行 | 来源 | 覆盖 bin | 状态`（与 `chapters.yaml` 的 `columns:` 一致）。

- 每行 = 一个约束；`代码符号`写 `文件:行` 或 `constraint 名`；`输入表行`指向 V5 的约束清单行；`来源`写规格章节或 D 号；`覆盖 bin` 与 `cov_map.yaml` 一致；`状态`写 `已实现/已确认/待确认/豁免`。
- **双向一致**：V5 每个 R-ID 在代码有锚点且在对账表有行；代码每个 `constraint` 在 V5 有行且在对账表有行；未登记锚点、未登记 constraint、锚点与表不一致都阻断（`VR1`–`VR4`）。

### 随机化调用点

逐条登记 `文件:行 | 对象 | 是否带 with | seed 来源 | 覆盖 bin`；`randomize()` 出现的每个点都要在文档有记录（`VR3`），白名单只允许公共层与 test 层的受控调用。

### 偏置与权重、非法组合、种子与复现、变更记录

- 偏置/权重与 V5 分布表逐条对应；调整权重属约束语义变化，按 L1 回修并回 V5/V6。
- 非法组合在代码里用排除约束或 `illegal_bins` 表达，命中即 `TB_ERROR`；不得用"概率很低"放过。
- 种子与复现写 seed 入口、复现命令、失败 seed 归档策略；replay/取证见 `rules/debug.md`。
- 变更记录写日期、改的 R-ID、原因、关联 D 号；改约束必须同步 V5 与 `rand_spec`，并在调试地图"变更记录"留锚点。

## 闸门

| 停点 | 闸门 | 规则 |
|------|------|------|
| V5 | `docs`、`rand` | VR0（文档缺 ID/来源/章节）、VR6（非法组合表空）、VR7（确认项无 D 号/defer）、`constraint_confirm` 确认记录 |
| V6 | `rand` | VR1（约束 ID 无代码锚点）、VR2（constraint 未登记）、VR3（未登记 randomize 调用点）、VR4（对账表双向不一致）、VR5（seed 写死） |

## 常见错误

- 约束写成定向值，随机用例实际只跑一个点
- 对账表手写一份、代码另改一套，`RAND-ID` 对不上
- 不检查 `randomize()` 返回值，约束冲突时静默用旧值
- `randc` 跨对象共享导致"同 seed 结果不同"
- 非法组合只写在文档、代码不排除
- 确认表写"已确认"但没有 D 号，或确认后改了文档没重新确认
- seed 写进 test 或序列正文

## 交付前自检

1. V5 章节齐、确认表每行有 D 号或 defer，确认动作已入库
2. 每个 R-ID 在代码有锚点、在 V5/对账表有行；每个 constraint 有文档行
3. 所有 `randomize()` 调用点已登记，返回值有检查
4. 非法组合有处理；分布/权重有理由；seed 只经运行参数
5. `gate <sys> --stop 5`、`--stop 6` 通过；V5 的 `vspec_review`、V6 的 `tb_review` 记录已登记
