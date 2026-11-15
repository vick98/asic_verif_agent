# 随机约束实现说明模板

> 作者：vick · 邮箱：ykun@yk9811.com

对应章节模型的 `rand_spec`（停点 V6）。产物：`vplan_doc/{sys}_rand_spec.md`，代码在 `testbench/{dut}/rand/`。正文从第 2 章起，章节与顺序以 `framework/templates/chapters.yaml` 的 `rand_spec` 条目为准；写法细则见 `rules/rand.md`，交付前自检见 `rules/roles/v_rand.md`。

## 2 实现结构

- 文件清单：`<dut>_tb_rand_pkg.svh`（约束类/包）、item 字段落点、sequence 场景约束落点；编译顺序写进 `.f`。
- 约束分层：item 层合法域/默认分布（`soft`）、sequence 层场景 `with`、test 层开关；三层职责不混。
- 类/约束命名：`c_<field>_<intent>`；每个约束块前 `// RAND-ID: R00x`；`// SPEC:` 指向 V5 行或规格章节。

示例：

| 层 | 文件 | 内容 | 例 |
|----|------|------|----|
| item | `comp/<dut>_tb_item.svh` | 字段合法域/默认分布 | `constraint c_len_range` |
| seq | `seq/<dut>_seq_<name>.svh` | 场景 `with` | `m_len == 8` |
| test | `tc/<dut>_<case>_test.sv` | 比例/开关、factory override | `err_rate=20` |

## 3 对账表

表头列固定为 `R-ID | 代码符号 | 输入表行 | 来源 | 覆盖 bin | 状态`（与 `chapters.yaml` 的 `columns:` 一致）。

| R-ID | 代码符号 | 输入表行 | 来源 | 覆盖 bin | 状态 |
|------|----------|----------|------|----------|------|
| R001 | `c_len_range`（`comp/<dut>_tb_item.svh:31`） | §4 第 1 行 | spec §4 | cg_<feature>.cp_len.* | 已确认 |
| R002 | `c_mode_valid`（同文件 :38） | §4 第 2 行 | 〔D<阶段>-NNN〕 | cg_<feature>.cp_mode.* | 已确认 |
| R003 | `c_data_width`（同文件 :44） | §4 第 3 行 | A011 | cg_<feature>.cx_<a>_<b> | 已确认 |

写作要点：`代码符号`写 `文件:行` 或约束名；`输入表行`指 V5 §4；`来源`写规格章节/D 号；`状态`取 `已实现/已确认/待确认/豁免`；**双向一致**：V5 每个 R-ID 在此有行，代码每个 `constraint` 在此有行。

## 4 随机化调用点

| 文件:行 | 对象 | 是否带 with | seed 来源 | 覆盖 bin |
|---------|------|-------------|-----------|----------|
| `seq/<dut>_seq_basic.svh:42` | `<dut>_item` | 否 | `+SEED=` | cg_<feature>.cp_len.* |
| `seq/<dut>_seq_bp.svh:36` | `<dut>_item` | 是（背压场景） | `+SEED=` | cg_<feature>.cx_<a>_<b> |
| `tc/<dut>_<case>_test.sv:58` | `<dut>_item_err` | 是（错误注入） | `+SEED=` | cg_<feature>.cp_<name>.err |

写作要点：所有 `randomize()` 调用点都要登记（`VR3`）；返回值必须检查；白名单只允许公共层与受控 test 调用。

## 5 偏置与权重

- 与 V5 §6 分布表逐条对应；写清 `dist` 权重、`solve…before` 顺序、边界比例；调整权重属约束语义变化，按 L1 回修并同步 V5。
- 不为"跑得到"把分布改成定向；定向场景放 sequence 的 `with`。

示例：

| R-ID | 偏置 | 权重/顺序 | 目的 |
|------|------|-----------|------|
| R001 | `m_len` 边界加权 | `1:=1, [2:8]:=3, [9:64]:=6` | 长包为主、短包/边界仍命中 |
| R003 | 先定长度后填数据 | `solve m_len before m_data` | 避免数据长度无解 |

## 6 非法组合

- 与 V5 §5 逐条对应；用排除约束或 `illegal_bins` 表达，命中即 `TB_ERROR`。
- 不得用"概率很低"放过；非法组合的处理方式在代码与文档一致。

示例：

| 非法组合 | 代码处理 | 命中行为 |
|----------|----------|----------|
| mode=2'b11 | `constraint c_mode_valid` 排除 | `illegal_bins` → `TB_ERROR` |
| len=0 | `c_len_range` 排除 | 随机化失败 → `uvm_fatal` |

## 7 种子与复现

- seed 入口：`+SEED=`/剖面参数；同 seed 两次一致、换 seed 摘要变化。
- 失败 seed 归档：`cases/<case_id>.json` + replay；replay 生成器与命令登记。
- 复现命令示例：`run sim --sys <sys> --tc <case> --seed <n>`。

## 8 变更记录

| 日期 | 改动 | R-ID | 原因 | 关联 D 号/审查 |
|------|------|------|------|----------------|
| <日期> | 收紧 len 上界 64→32 | R001 | 覆盖 bin 命中率低 | 〔D<阶段>-NNN〕 |
| <日期> | 新增背压场景约束 | R009 | 补覆盖缺口 | CK-006 |
