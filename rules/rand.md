# 随机约束

> 作者：vick · 邮箱：ykun@yk9811.com

随机约束的**定义与确认前移到 VPLAN（行 2）**：算法约束（AC-ID + 公共 R-ID）与硬件约束（HC-ID）作为 VPLAN 的约束清单登记，确认动作走 `constraint_confirm` 点选入库，**没有确认记录的 V2 不得送审**。行 5（公共随机约束实现）只做实现：`testbench/{dut}/rand/` + `vplan_doc/{sys}_rand_spec.md`，与 V2 的约束清单**双向对账**。两段分别由 `v_plan`（V2）与 `v_rand`（V5）写。模板见 `rules/templates/rand_spec.md`。

## 约束分层

| 层 | 放什么 | 落点 | 谁能改 |
|----|--------|------|--------|
| V2（VPLAN） | 公共合法域：参数范围/枚举、算法交叉约束、硬件配置合法组合、非法组合排除、默认分布 | `vplan_doc/{sys}_vplan.md` 的 AC/HC 清单 | `v_plan`（确认走 `constraint_confirm`） |
| item 层 | 字段物理合法性、默认分布（`soft`） | `<dut>_tb_item.svh` | `v_rand`（字段本身归 `v_env`，约束归 `v_rand`） |
| sequence 层 | 场景约束（`with` 覆盖默认分布）、节奏 | `seq/` | `v_env` |
| 用例层 | **只允许追加或收窄**：固定（`param == value`）、半随机（集合 ⊆ 公共合法域）、全随机（引用 R-ID 不收窄） | `tc/` | `v_env` |
| cfg 层 | 运行期开关（`len_max`、`err_rate`、`bp_en`），不是约束本身 | `<dut>_tb_cfg.svh` | `v_env` + 用例覆盖 |

纪律：**用例层不得绕过、放宽或重写公共合法域**（"test 层只改比例/开关"的限制已按方案 §8.1 调整为允许固定/半随机收窄）；非法组合用独立错误注入机制表达，不靠关闭公共约束实现；`soft` 只用于 item 层默认倾向；约束名 = 文档 ID（`c_<field>_<intent>` ↔ `R-ID`）。禁止在 item 的 `constraint` 里读外部 cfg（结果随调用时机变化、不可复现）。

## V2：约束清单与确认（VPLAN 内）

VPLAN 的约束清单两张表（`vplan` 闸门 `VP6`/`VP7` 逐行核对）：

- **算法约束（AC 清单）**：`AC-ID | R-ID | 参数 | 合法取值/范围 | 默认 | 交叉约束 | 非法组合 | 关联功能点 | 覆盖 bin`。每行必须带公共 R-ID——R-ID 是 V5 实现、用例引用与覆盖率对账的公共键。确实没有算法约束时整句声明"无算法约束"。
- **硬件约束（HC 清单）**：`HC-ID | 前置条件 | 门控/开关 | 配置顺序 | 允许时点 | 等待条件 | 异常与复位`。硬件工作流程不直接等同于随机约束，由 VSPEC 的配置流程（CFG）消费。没有时整句声明"无硬件约束"。
- **确认**：随机约束取值/分布/非法组合必须经 `constraint_confirm` 点选入库（决策动作，带 D 号）；确认绑定 VPLAN 摘要，改公共约束要重新确认（`VR7`）。

## V5：公共约束实现

`testbench/{dut}/rand/{dut}_tb_rand_pkg.svh` + `vplan_doc/{sys}_rand_spec.md`。

### 代码侧

- 每个 constraint 块前写 `// RAND-ID: R001`；约束名 `c_<field>_<intent>`，同 `R-ID` 一一对应。
- `randomize()` 的返回值**必须检查**：`if (!req.randomize()) \`uvm_fatal("RAND", "...")`；`randomize() with {...}` 与显式 `start_item/finish_item` 配合，不用 `uvm_do*` 宏。
- seed 只从运行参数来（`+SEED=`/剖面参数），**禁止写死**；`$urandom`/`randcase` 选场景属不可复现写法，不用。
- `rand_mode`/`constraint_mode` 只在 test 的 `build_phase`/`start_of_simulation_phase` 一次性设定并打印，不在 `body()` 中途开关。
- 不把约束写成定向值：定向场景由 sequence/test 的 `with` 收窄，item 约束保留合法域。
- 约束包独立于 `<dut>_tb_pkg` 或由它 include，编译顺序写进 `.f`。

### 对账表与 VPLAN 双向对账

`rand_spec.md` 的"对账表"列固定为 `R-ID | 代码符号 | 输入表行 | 来源 | 覆盖 bin | 状态`（与 `chapters.yaml` 的 `columns:` 一致）。

- 每行 = 一个约束；`代码符号`写 `文件:行` 或 `constraint 名`；`输入表行`指向 V2 的 AC 清单行；`来源`写规格章节或 D 号；`覆盖 bin` 与 `cov_map.yaml` 一致；`状态`写 `已实现/已确认/待确认/豁免`。
- **双向一致（三向）**：V2 每个 AC 的 R-ID 在代码有锚点且在对账表有行；代码每个 `constraint` 在对账表有行且**在 VPLAN 登记**（代码自造公共约束 = 绕过 V2 确认，`VR2` 直接违例）；锚点、文档、代码三方不一致都阻断（`VR1`–`VR4`）。

### 随机化调用点、偏置与权重、非法组合、种子与复现、变更记录

- 逐条登记 `文件:行 | 对象 | 是否带 with | seed 来源 | 覆盖 bin`；`randomize()` 出现的每个点都要在文档有记录（`VR3`）。
- 偏置/权重与 V2 分布语义对应；调整公共权重属约束语义变化，退回 V2/V5 重审。
- 非法组合在代码里用排除约束或 `illegal_bins` 表达，命中即 `TB_ERROR`；不得用"概率很低"放过。
- 种子与复现写 seed 入口、复现命令、失败 seed 归档策略；replay/取证见 `rules/debug.md`。
- 变更记录写日期、改的 R-ID、原因、关联 D 号；改公共约束必须同步 V2（VPLAN）与 `rand_spec`，并按影响面级联退回。

## 闸门

| 停点 | 闸门 | 规则 |
|------|------|------|
| V2（VPLAN） | `vplan` | VP6（AC 清单/R-ID 缺失）、VP7（HC 清单缺失）、VR7（缺 `constraint_confirm` 确认记录） |
| V5（公共约束实现） | `rand` | VR1（约束 ID 无代码锚点）、VR2（constraint 未登记或未在 VPLAN 登记）、VR3（未登记 randomize 调用点）、VR4（对账表双向不一致）、VR5（seed 写死） |

## 常见错误

- 约束写成定向值，随机用例实际只跑一个点
- 对账表手写一份、代码另改一套，`RAND-ID` 对不上
- 代码自造 R-ID、VPLAN 没登记（绕过 V2 确认）
- 用例层放宽公共合法域（半随机集合越出公共域）
- 不检查 `randomize()` 返回值，约束冲突时静默用旧值
- `randc` 跨对象共享导致"同 seed 结果不同"
- 非法组合只写在文档、代码不排除
- 确认后改了 VPLAN 约束清单没重新确认
- seed 写进 test 或序列正文

## 交付前自检

1. V2 的 AC/HC 清单齐、每行有 R-ID，确认动作已入库
2. 每个 R-ID 在代码有锚点、在 V2/对账表有行；每个 constraint 有文档行且在 VPLAN 登记
3. 所有 `randomize()` 调用点已登记，返回值有检查
4. 非法组合有处理；分布/权重有理由；seed 只经运行参数
5. `gate <sys> --stop 2`（VP6/VP7/VR7）、`--stop 5`（VR1–VR5）通过；V2 的 `vspec_review`、V5 的 `tb_review` 记录已登记
