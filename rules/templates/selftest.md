# 平台自测报告模板

> 作者：vick · 邮箱：ykun@yk9811.com

对应章节模型的 `selftest`（停点 V11）。产物：`evidence/{sys}_tb_selftest.md`。正文从第 2 章起，章节与顺序以 `framework/templates/chapters.yaml` 的 `selftest` 条目为准；判据见 `rules/sim.md` 与 `rules/debug.md`，交付前自检见 `rules/roles/v_regress.md`。**"能跑"不算过：注错必须被抓、同 seed 必确定、交叉核对必做。**

## 2 自测范围

- 被自测的平台版本（`testbench/` 摘要）、DUT 形态（stub/行为模型）、覆盖的组件/checker/test 清单。
- 不在自测范围内的项与理由；依赖的交付包级别（pre-RTL 用 `plan` 级）。

示例：平台 `testbench/<dut>/`（comp 6/seq 4/tc 12/cov）；stub 1 个；覆盖 CK-001…CK-006。

## 3 方法矩阵

表头列固定为 `ST-ID | 类别 | 期望 | 实际 | 运行记录 | 结论`（与 `chapters.yaml` 的 `columns:` 一致）。

| ST-ID | 类别 | 期望 | 实际 | 运行记录 | 结论 |
|-------|------|------|------|----------|------|
| ST-01 | 编译/elaboration | compile_only PASS，无 error/warning 阻断 | PASS | R0xxx | 通过 |
| ST-02 | stub 冒烟 | `RESULT : PASS`，`cases_run` 与清单一致 | PASS，cases_run=12 | R0xxx | 通过 |
| ST-03 | 正向检查器 | scb PASS、断言 PASS，Total checks>0 | PASS，checks=4096 | R0xxx | 通过 |
| ST-04 | 注错（mutant） | scb/断言**必须 FAIL**，首错落在预期 CHECK-ID | FAIL，首错 CK-001 | R0xxx | 通过 |
| ST-05 | 覆盖模型命中 | 每个 covergroup 至少一个 bin 命中 | 3/3 组命中 | R0xxx | 通过 |
| ST-06 | RAL 前门/后门/复位/未映射地址 | 镜像一致、未映射报错 | 镜像一致；错误响应 | R0xxx | 通过（有寄存器时） |
| ST-07 | 确定性 | 同 seed 两次一致；换 seed 变化 | 一致；换 seed 摘要变化 | R0xxx/R0xxx | 通过 |
| ST-08 | 日志/结果协议 | `RESULT`、`[CASE_END]`、超时行数正确 | 全配对 | R0xxx | 通过 |
| ST-09 | refm vs C 模型/golden 交叉 | 三方一致或差异有解释 | 一致（≤容差） | R0xxx | 通过 |

写作要点：ST-01…ST-05、ST-07、ST-08 为强制；ST-06 有寄存器时强制；ST-09 在 `refm_mode≠none` 时强制。每个"实际"都要有 R 号；不许写"已自测通过"无记录。

## 4 注错结果

- 每个 checker 类至少一个 mutant（数据路径/控制路径/时序握手/配置），逐条写：mutant、改哪、期望失败点、实际失败 CHECK-ID、是否抓到。
- 抓不到就是阻断：先修 checker/平台，再重测；不得改期望让 mutant "通过"。
- 恢复 stub 后再跑一次正向，确认仍 PASS。

示例：

| mutant | 改动 | 期望首错 | 实际 | 结论 |
|--------|------|----------|------|------|
| M1 | `o_data <= i_data + 1` | CK-001 数据不符，diff=1 | CK-001，diff=1 | 抓到 |
| M2 | 丢一拍 valid | CK-004 握手 | CK-004 | 抓到 |
| M3 | 错误地址映射 | CK-002 地址不符 | CK-002 | 抓到 |

## 5 确定性

- 同 seed 两次运行：用例数/通过数/激励摘要一致；换 seed：激励摘要变化。
- 聚合 test 每用例前复位/重下发配置/清计数/RAL reset；记录 seed 与摘要。
- 不确定性（同 seed 不同结果）按平台缺陷（race/状态污染）登记事项，不放过。

## 6 交叉核对

- refm vs C 模型 vs golden：同一输入喂多套模型，差异 ≤ 容差或给出解释；C 模型接入 sanity（wrapper 加载/比对通道有真实比对，不查校准记录）。
- `refm_mode=none`：写兜底 oracle（golden/SVA）的交叉结论。
- 交叉核对不通过时先查模型接入与容差，不先改 DUT/期望。

## 7 结论

- 列出 ST 项通过/失败汇总、注错覆盖的 checker 类、确定性结论、交叉核对结论。
- 结论只有两种：`平台自测通过，可进 V12` 或 `不通过（列阻断项/事项号）`。
- 在途调试事项必须为 0；平台代码改动后重跑本报告（指纹变化）。
