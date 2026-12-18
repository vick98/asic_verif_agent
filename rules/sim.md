# 仿真与回归

> 作者：vick · 邮箱：ykun@yk9811.com

仿真、编译、覆盖率、DPI 与门级一律用 `python3 script/framework.py run`；工具与主机只写在 `toolchain/profiles/`。本规则写场景、通过判据、多 seed、长任务、覆盖率阈值来源与长随机参数；调试顺序见 `rules/debug.md`，用例记录见 `rules/debug.md` 与 `rules/templates/regress_plan.md`。

## 运行能力与场景

| 能力 | 场景 | 用途 | 判据 | 主要停点 |
|------|------|------|------|----------|
| `sim` | `sys`（不带 `--tc` 过滤） | 当前 active 用例集全量回归（含迭代增量 `tc/it/`） | `cases_run = 用例数 × seed 数`、逐 seed 全 PASS、无 crash；带 `--iteration IT-xxx` 绑定迭代、带 `--final` 标记最终全量 | V13/V16 |
| `selftest` | — | pre-RTL 平台自测（stub/注错/确定性） | `RESULT : PASS` 且 `Total checks > 0`；注错必 FAIL | V11 |
| `smoke` | — | **全部基础用例**冒烟与平台准入（冒烟集 = case catalog basic 全集，无缺跑/替代） | 基础 CASE×seed 全 PASS、无骨架/在途事项 | V12 |
| `regression` | — | 长随机/夜间/多 seed 批量 | 同 `sim --scenario sys` 的全量判据 + 长随机参数登记 | V13 |
| `gls` | — | 网表/门级子集 | 功能 + 时序 + X 三条并列 | V15 |
| `coverage` | — | 覆盖率收集与合并（`--iteration IT-xxx` 中间 collect；`--final` 最终准出） | collect 绑定本轮回归、已合并、不查阈值；final 绑最终全量回归、阈值合规 + 逐 bin（`checks.bin_hits`） | V13/V14 |

- 模块级平台用 `scope: module` + `dut:` 声明；工作目录、`.f` 清单、编译单元由剖面与平台决定，规则不写厂商命令。
- `--dry-run` 只打印命令与解析结果，不写运行记录、不算通过。
- **轻运行档** `--stage compile|elaborate|list`（只对 `sim` 生效，缺省 full）：只编译 / 编译+elaboration / 只列将执行的用例×seed 清单（清单落 `<sys>/work/sim_list.log`，不执行任何工具）。轻档同样记 R 号并带 `scope.stage` 标记、旁挂 junit，但**不作全量口径证据**——V13/回归判据统计显式跳过 `stage≠full` 的记录，冒烟/自测/全量闸门的"最近运行"选择器同样只认全量口径。
- junit 派生物：每次记 R 号时旁挂 `work/junit/<R号>.xml`（生成物，请勿手改；`--no-junit` 可跳过），仅供外部 CI 看板消费，R 号证据制度不变。
- `run` 的进程退出码只分三档：`0` 通过或 dry-run；`1` 失败或错误；`3` 当前剖面未提供该能力（`unavailable`，走裁决豁免路径，**不算通过**）。
- **迭代口径（方案 §9.2）**：sim/coverage 记录带 `--iteration IT-xxx`（进 `scope.iteration`）与 `--final`（最终全量/最终收集标志，签核只认 final 证据）；运行记录带 `scope.case_set`（active 用例集摘要）——**新增 active 用例后，旧 full regression 不再算当前全量**，闸门按摘要比对要求重跑。

## run 契约

- 运行记录含：能力、场景、输入摘要（RTL/网表/TB/model/golden/UVMDIR 摘要）、状态、检查项（逐 test×seed 结果、`cases_run`、`failures[]`、覆盖率五项）、产物路径、工具版本、`scope`、时间。
- 运行记录是"通过"的唯一证据（硬不变量 1）：文档只引用 R 号，不抄日志；停点指纹会因运行记录绑定的输入摘要变化而失效。
- `run` 只做工具调用与结果判定，不改 TB、不改期望；失败原因归属按 `rules/debug.md` 的八类。
- 长任务只走后台作业：`--detach` 起作业并立即返回作业号；`run wait --job <作业号>` 取结论；`run jobs` 列状态。作业文件与输出在 `<sys>/work/jobs/`，不手改。

## 通过协议

判定只认日志协议，不认进程退出码：

- `RESULT : PASS/FAIL` 只由 scoreboard 的 `report_phase` 打一行；`fail_cnt == 0` 且 `UVM_ERROR`/`UVM_FATAL` 计数为 0 且 `Total checks > 0` 才是 PASS。
- 每条用例 `[CASE_START]` / `[CASE_END]` 配对；`cases_run` 先按 `[CASE_END]` 行数核对，记录里没有该计数时退回 `RESULT` 行数。
- 全量回归判据：`scenario=sys`、不带 `--tc`、`cases_run = tc_all 用例数 × seed 数`、逐 seed 全 PASS、无 crash；缺一不算全量。
- 一次比对都没有判 FAIL；`SEED_CRASH`、`UVM_FATAL`、超时行计失败。
- 失败摘要必须在任何 verbosity 下可见（`UVM_LOW`）；长随机只打错误与 `[CASE_END]`。

## 多 seed 与复现

- seed 只从运行参数来（`+SEED=`/剖面 `seed.arg`），业务代码不写死 seed。
- 每用例 seed 数、是否进签核回归、失败 seed 是否归档，写 `case_plan` 的"种子策略"与回归计划。
- 失败必须可由 `cases/<case_id>.json` + replay 复现同一条首错；replay 默认不进覆盖率/门级门槛（`rules/debug.md`）。
- 同 seed 两次运行结果必须一致（确定性）；不一致按平台缺陷（race/状态污染）处理，不能当"偶发"放过。
- **历史优先级调度**（多用例×多 seed 全量批次默认生效）：失败且未修最先 → 失败但依赖输入已更新 → 无历史新用例 → 通过但依赖有更新 → 稳定通过；集内按历史耗时降序，分片"取最长补最短"。数据全部来自 R 号运行记录（轻档不参与），只定顺序与分片、不改判据不跳用例；无历史时顺序与现状一致。调度计划进运行记录 `checks.schedule`，供分批派工消费。
- **失败聚类**：`case cluster <sys> [--run R号]` 按 9 类有序分类 + 归一化签名列出 top 聚类；回归小结先报 top 聚类与代表失败，再逐个排查（见 `rules/templates/regress_plan.md` 第 6 节）。

## 长任务与后台作业

```text
python3 script/framework.py run regression --sys <sys> --seeds <n> --detach
python3 script/framework.py run jobs [--sys <sys>]
python3 script/framework.py run wait --job <作业号> [--timeout <秒>]
```

- `--detach` 把请求写入 `<sys>/work/jobs/<作业号>.json`，后台进程完整跑同步流程（含写运行记录、持工作目录锁）；父进程立即打印作业号。
- `run wait` 等到作业结束，退出码与同步运行一致；超时返回 `124`，作业继续跑。
- 运行记录只在作业完成时写一次；作业失败也写记录并标 `failed`，原因留 `error`。
- 主持者不阻塞等待：派工后结束回合，用 `run jobs`/`run wait` 在需要时收结论（`rules/team.md`）。

## 覆盖率阈值（来源顺序）

代码覆盖四项（line/cond/fsm/tgl）与功能覆盖（func）的生效阈值按顺序取：

1. 框架默认（line 80 / cond 70 / fsm 80 / tgl 60 / func 100）
2. 剖面 `coverage_defaults`（可整体上调或在其权限内调整）
3. 子系统 `testbench/cov_gate.txt`（只对本实例生效，**只能上调**）

`cov_gate.txt` 规则：每行 `key=value`，key 取 line/cond/fsm/tgl/func，`#` 注释，允许百分号；高于生效值则上调；低于生效值**不生效**，除非登记豁免——豁免必须带规则号 `COV` 并指向已入库裁决，否则整体判 fail 并逐项列出违规。四项中为 `--` 的指标标 `na`；报告格式由剖面解析，框架只比较数值。

## 长随机参数

- 长随机形态：夜间聚合 test（一 seed 跑多个用例）、失败按用例拆开重跑；每用例每用例前复位/重下发配置/清计数/RAL reset，避免状态污染。
- 性能开关：波形关、verbosity `UVM_LOW`/`UVM_NONE`、逐事务打印 `UVM_HIGH`、覆盖率单独跑、一次编译多次运行、多 seed 并行分片（受 license 限制）、wall 上限。
- 长随机参数登记：jobs/seeds/wave/coverage/verbosity/max_quit 与 wall 上限写进 `regress_doc/{sys}_regress_plan.md` 的"并行与算力""种子策略"章（`REG4`）；其中 `--jobs`/`--verbosity` 不是 `run` 旗标（并行度与打印级别属剖面参数与计划登记项），`--timeout` 只是 `run wait` 的旗标，run 侧超时用 `--timeout-us`。
- 错误即停 vs 继续：开发/首次跑用 fail-fast（首个 `UVM_ERROR` 退出），夜间回归/覆盖率用累计模式；聚合 test 必须逐用例打 `[CASE_END]`。

## 闸门

| 停点 | 闸门 | 判据 |
|------|------|------|
| V12 | `sim`（`--scenario smoke`，全基础）+ `smoke` + `handoff` | 全部基础 CASE×seed 全 PASS（`full_regression`、`case_set` 一致）；无骨架/占位；无在途调试事项 |
| V13 | `sim`（iteration）+ `regress` + `coverage`（collect） | 当前 active 集全量×seed（case_set 与当前一致、scope.iteration 绑定）、失败有 case record、replay 复现、冻结 RTL 绑定、长随机参数登记、归档种子进清单；collect 覆盖真实/绑定/归因；开放迭代与 `thresholds.advanced_plateau_rounds` 瓶颈判据（`rules/cov.md`） |
| V14 | `coverage`（final） | `--final` 收集绑定最终全量回归、三类仓逐 bin 命中或豁免（`CC6`）、阈值合规、无开放迭代（`rules/cov.md`） |

## 常见错误

- 拿单次 pass、冒烟结果、轻运行档（compile/elaborate/list）或 dry-run 冒充全量回归
- 只看退出码不看 `RESULT`/`[CASE_END]`
- 用例数对不上 `tc_all × seed` 还判通过
- seed 写死或"多跑几个 seed 碰运气"代替复现
- 长随机开波形/高 verbosity，日志拖垮仿真
- 覆盖率阈值下调没有 D 号
- 前台卡长任务，把会话墙钟耗光

## 交付前自检

1. 判定基于运行记录 R 号与 `RESULT`/`[CASE_END]`，没有自报数字
2. 全量回归满足 `scenario=sys`、无 `--tc`、`cases_run = 用例数 × seed 数`
3. seed 由运行参数注入；失败有 case record 与 replay 同错复现
4. 覆盖率记录绑定最近全量回归且已合并；阈值只上调
5. 长任务后台执行并已收结论；`pytest`/闸门按 `gate <sys> --stop 12/13/14` 通过
