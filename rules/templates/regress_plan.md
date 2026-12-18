# 回归计划模板

> 作者：vick · 邮箱：ykun@yk9811.com

对应章节模型的 `regress_plan`（停点 V13）。产物：`regress_doc/{sys}_regress_plan.md`。正文从第 2 章起，章节与顺序以 `framework/templates/chapters.yaml` 的 `regress_plan` 条目为准；判据见 `rules/sim.md` 与 `rules/debug.md`，交付前自检见 `rules/roles/v_regress.md`。

## 2 分层与触发

| 层 | 范围 | 触发 | 波形 | 日志 | 判据 |
|----|------|------|------|------|------|
| 冒烟 | 全部基础用例（case catalog basic 全集） | RTL 变更/每日 | off | 默认 | 基础 CASE×seed 全 PASS（V12） |
| 夜间回归 | 全量用例 × seed | 每晚 | off | 错误+摘要 | cases_run = 用例数 × seed 数 |
| 长随机 | 全量 + 多 seed | 签核前/持续 | off | UVM_LOW/UVM_NONE，只打错误与 [CASE_END] | 全量 + 多 seed + 无 crash |
| 调试复跑 | 单用例 | 失败后 | 单用例开 | UVM_HIGH | 同 seed 复现同一错误 |

写作要点：分层与 `case_plan` 的种子策略一致；长随机不复用冒烟口径；门级子集另见 `gls_plan`。

## 3 种子策略

- 每用例 seed 数、签核回归用哪些 seed、失败 seed 是否归档进回归清单、`randc` 的周期语义。
- seed 只从运行参数来；同 seed 两次一致、换 seed 摘要变化。
- 归档种子（`case list --archive`）进回归清单，作为防回归用例（默认 `gate: false`）。

示例：全量 12 用例 × 3 seed（1/4242/7777）；失败 seed 自动归档；签核回归用 3 seed 全量。

## 4 波形与日志策略

- 波形默认关；失败复跑单用例开波形（`--wave fsdb/vcd`）；波形文件由公共宏按用例切分命名。
- 日志级别：长随机 `UVM_LOW`/`UVM_NONE`；逐事务 `UVM_HIGH`；失败摘要 `UVM_LOW` 必可见。
- 单用例日志行数预算；超预算记平台问题；日志重定向到文件，stdout 只留结果。

## 5 并行与算力

- `--jobs`、license 限制、分片方式；同一 `(sys, scenario)` 工作目录本地串行（框架锁），不并行抢同一目录。
- 长任务后台执行：`run … --detach` + `run wait --job`；作业文件在 `work/jobs/`。
- 算力/时长估算与失败即停策略（开发 fail-fast，夜间累计）。

## 6 失败分诊与用例记录

- 失败按 `rules/debug.md` 分诊：**小结先报 top 聚类再逐个排查**——`case cluster <sys> [--run R号]`（9 类有序分类 + 归一化签名聚类）→日志→case record→replay→波形→归属八类。
- `cases/<case_id>.json` 字段：case_id/run_id/test/seed/regression/versions{rtl,tb,refm,model,golden,uvm,tool}/config/constraint_ids/stimulus_digest/first_error/wave/repro_cmd；有首错时自动带 category/tags/signature（聚类字段，引擎写入）。
- replay 必须同错复现；不复现升级为 tb race；修复后 replay 进清单。
- 失败去重：同签名（同聚类）优先合并，再按同首错/同约束组合合并，不重复开事项。

## 7 归档种子

| 归档 seed | 用例 | 归档原因 | 进回归清单 | 运行记录 |
|-----------|------|----------|------------|----------|
| 4242 | CASE-<MOD>-004 | 曾暴露 rtl 缺陷 | 是 | R0xxx |
| 7777 | CASE-<MOD>-009 | 边界覆盖 | 是 | R0xxx |

写作要点：归档种子必须有来源与当前状态；replay 用例默认不进覆盖率/门级门槛。

## 8 报告与升级

- 每轮回归出 `evidence/{sys}_regress_report.md`（批次/统计/分诊/case record/归档种子/结论）。
- 升级路径：同事项 ≥5 轮不收敛、失败率异常、`state verify` 失败、EDA 不可达 → 按升级上报（`rules/methodology.md`）。
- 回归记录绑定冻结 RTL/交付包摘要；换包/改 RTL 即须重跑，不拿旧记录充数。
