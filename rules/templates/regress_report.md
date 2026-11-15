# 回归报告模板

> 作者：vick · 邮箱：ykun@yk9811.com

对应章节模型的 `regress_report`（停点 V13）。产物：`evidence/{sys}_regress_report.md`。正文从第 2 章起，章节与顺序以 `framework/templates/chapters.yaml` 的 `regress_report` 条目为准；判据见 `rules/sim.md`，交付前自检见 `rules/roles/v_regress.md`。

## 2 批次与版本

| 项 | 内容 |
|----|------|
| 批次号/运行记录 | R0xxx（`scenario=sys`，不带 `--tc`） |
| 交付包/冻结版本 | <pkg-id> / RTL 摘要 / TB 摘要 / refm-model 摘要 |
| seed 集合 | 1/4242/7777（或归档 seed 列表） |
| 工具/UVM 版本 | <tool> <ver> / UVM 1.2 |
| 时间/算力 | 起止时间、jobs、wall |

写作要点：运行记录绑定的输入摘要必须与冻结五元组一致；换包/改 RTL 的旧记录不列。

## 3 通过失败统计

| 用例 | seed 数 | pass | fail | 结论 |
|------|---------|------|------|------|
| CASE-<MOD>-001…012 | 3 | 36 | 0 | 全 PASS（cases_run=36） |

写作要点：`cases_run = 用例数 × seed 数`；逐 seed 结果全 PASS；无 crash；一次比对都没有判 FAIL；统计来自运行记录，不手算。

## 4 失败分诊与去重

| 失败 | 用例/seed | 首条 TB_ERROR | 归属 | 事项 | 去重 |
|------|-----------|----------------|------|------|------|
| F1 | CASE-<MOD>-004/4242 | CK-002 exp!=act | rtl | M0xx | 与 F3 同因合并 |

写作要点：归属八类之一；每条失败有事项号；同首错/同约束组合合并去重；修复后状态更新。

## 5 用例记录

| case record | 用例 | seed | 复现命令 | replay 结果 |
|-------------|------|------|----------|-------------|
| `cases/<case_id>.json` | CASE-<MOD>-004 | 4242 | `run sim --sys <sys> --tc <case> --seed 4242` | 同错复现 |

写作要点：失败必有用例记录；replay 必须同错复现，否则升级 tb race；修复后 replay 进回归清单。

## 6 归档种子

| 归档 seed | 用例 | 原因 | 进清单 | 当前结果 |
|-----------|------|------|--------|----------|
| 4242 | CASE-<MOD>-004 | 曾暴露 rtl 缺陷 | 是 | PASS（修复后） |

## 7 结论

- 结论只允许：`回归通过（冻结版本，cases_run 符合，逐 seed PASS，无在途事项）` 或 `不通过（列阻断项）`。
- 写清未关闭项、豁免（D 号）、残余风险；在途调试事项必须为 0 才能进 V14/V15。
- 引用的 R 号、case record、归档种子路径必须真实存在。
