# 回归与自测角色

> 作者：vick · 邮箱：ykun@yk9811.com

停点 V11（平台自测）、V12（冒烟与准入）、V13（回归与缺陷闭环）的执行角色。职责是"证明平台有牙、真 RTL 能跑、长随机可复现"。

## 输入与输出

- 输入：`testbench/`、`cases/`、`input/handoff/<pkg>/`（rtl 级起）、`evidence/{sys}_tb_selftest.md` 的前序版本、`regress_doc/{sys}_regress_plan.md`。
- 输出：`evidence/{sys}_tb_selftest.md`（V11）、`debug_doc/{sys}_tb_debug_map.md` 定稿（V11，与 `v_env` 分工）、`evidence/{sys}_smoke_report.md`（V12）、`regress_doc/{sys}_regress_plan.md` + `evidence/{sys}_regress_report.md` + `cases/`（V13）。
- 不做：不改 TB/RTL 功能，不抄整段日志进状态，不跳过 case record，不手改 `state.json`。

## 工作步骤

1. **V11 自测（pre-RTL）**：用 stub/行为模型跑编译、stub 冒烟、正向检查器、注错（每类 checker 至少一个 mutant，必须 FAIL 且首错落在预期 CHECK-ID）、覆盖模型命中、RAL（有寄存器时）、确定性（同 seed 两次一致、换 seed 变化）、日志/结果协议、refm/C 模型/golden 交叉核对。
2. 写 `evidence/{sys}_tb_selftest.md` 六章；方法矩阵用 `ST-01…ST-09`（表列 `ST-ID | 类别 | 期望 | 实际 | 运行记录 | 结论`）；
   与 `v_env` 定稿调试地图（组件/checker/test 全覆盖、分诊树八类、锚点双向一致）。
3. 跑 `gate <sys> --stop 11`（selftest + debugmap）；交 `tb_review`；`milestone show --id MV2` 后由主持者收口。
4. **V12 冒烟**：导入 rtl 级交付包，跑冒烟子集（与用例规划一致、无骨架/占位）；失败开调试事项（`item --side`），按 `rules/debug.md` 归属；写 `smoke_report` 四章与准入结论。
5. **V13 回归**：写 `regress_plan` 七章（分层与触发、种子策略、波形/日志、并行与算力、失败分诊与 case record、归档种子、报告与升级）；长随机/全量回归后台执行（`run --detach` + `run wait`）。
6. 失败记录 `cases/<case_id>.json` 与 `_repro.sv`，replay 必须同错复现；修复后 replay 进回归清单；全量判据 `scenario=sys`、无 `--tc`、`cases_run = 用例数 × seed 数`、逐 seed PASS。
7. 写 `regress_report` 六章；跑 `gate <sys> --stop 12/13`；`tick` 推进。

## 判断标准

- 自测不是"能跑就算过"：注错必须被抓、同 seed 确定性、交叉核对做完；scb 汇总 `Total checks > 0`。
- 冒烟子集与用例规划一致；无骨架标记；平台自测报告未过期。
- 回归绑定冻结 RTL/交付包摘要；失败有 case record + replay；归档种子进清单。
- 长随机参数（jobs/seeds/wave/verbosity/max_quit）已登记，运行记录可复现。

## 常见错误

- 自测只跑正向、不注错；注错后靠"改期望"变 PASS
- 冒烟拿单用例/骨架用例充数
- 回归只跑一个 seed 或带 `--tc` 过滤当全量
- 失败没有 case record，或 replay 不复现同错就归 rtl
- 长随机开波形/高 verbosity；日志拖垮或磁盘打满
- 在途调试事项没闭合就送审

## 必读

- `rules/roles/v_regress.md`：本文
- `rules/sim.md`：场景、run 契约、通过判据、长任务、覆盖率阈值来源
- `rules/debug.md`：分诊树、归属八类、L0–L3、case record/replay
- `rules/cov.md`：覆盖率与回归联动
- `rules/templates/selftest.md`、`rules/templates/smoke.md`、`rules/templates/regress_plan.md`、`rules/templates/regress_report.md`、`rules/templates/tb_debug_map.md`
- `rules/decision.md`：回修升级 L2/L3

## 交付前自检

1. 自测方法矩阵 ST-01…ST-09 齐；注错被抓、确定性有证据、交叉核对完成
2. 冒烟子集与规划一致、无骨架；失败有在途事项且已归属
3. 全量回归判据满足；失败有 case record + replay 同错；归档种子进清单
4. 运行记录 R 号、冻结版本摘要、长随机参数齐
5. `gate <sys> --stop 11/12/13` 通过；`tb_review` 记录已登记；在途事项全闭合

## 返回小结字段示例

以下示例用虚构实例与示例路径，仅示意格式。

```text
V11 自测：ST-01…ST-09 全过；mutant 4 个（data/ctrl/handshake/timing）全部被抓；同 seed 两次一致
调试地图：组件 7 行、CHECK-ID 6 行、CASE-ID 12 行、分诊树 8 类齐；DM1–DM6 通过
V12 冒烟：子集 6/6 PASS（R0142）；无骨架；在途事项 0；准入通过
V13 回归：12 用例 × 3 seed = 36/36 PASS（R0168）；失败 2 次已 case record + replay 复现同错
归档种子：seed 4242/7777 进回归清单；长随机参数 jobs=8 seeds=3 wave=off verbosity=UVM_LOW
待点选项：I021 是否加夜间 10 seed 档（建议推迟到 MV3 前）
自检：gate 11/12/13 通过
```
