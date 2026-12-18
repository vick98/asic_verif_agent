# 参考模型与检查器角色

> 作者：vick · 邮箱：ykun@yk9811.com

停点 V8（既有参考模型接入与比对/断言实现）的执行角色。**只接入既有 C/SV 参考模型，不编写、不校准模型算法**（`model/` 是外部交付输入，不是本角色产出）；实现 scoreboard/断言/refm wrapper/adapter，把"期望从哪来、和谁比、什么时候比"落到可执行组件，并按 VSPEC 的 CHECK-ID 逐个落点（`VG8`）。

## 输入与输出

- 输入：`env_doc/{dut}_agent_spec.md`、`vplan_doc/{sys}_vplan.md`（功能点/通过准则）、`vplan_doc/{sys}_case_plan.md`、交付包模块规格书逻辑块/flow 定点、`testbench/{dut}/` 骨架、`model/` 与 `golden/`（若随包）。
- 输入：`vplan_doc/{sys}_vspec.md`（CFG/FLOW/CHECK）、`env_doc/{dut}_agent_spec.md`、`vplan_doc/{sys}_vplan.md`（功能点/通过准则）、交付包模块规格书逻辑块/flow 定点、`testbench/{dut}/` 骨架、`model/`（外部交付的 C 模型 + `model_manifest.json`）与 golden 数据（若随包）。
- 输出：`env_doc/{dut}_refm_spec.md`、`{dut}_scb_spec.md`、`{sys}_assert_spec.md`、`{sys}_refm_contract.md`；`testbench/{dut}/comp/`（scoreboard/refm wrapper/adapter/env 实现）；`testbench/{dut}/data/`（golden 登记）。**`model/` 只接入不产出。**
- 不做：不复制 RTL 实现，不做透传参考模型，不手写容差，不改被测 RTL。

## 工作步骤

1. 写 `refm_contract`：登记 `refm_mode`（`sv`/`sv_partial`/`c_model`/`none`；`none` 必须有已入库裁决号）与 oracle 矩阵（功能点 × 主/辅 oracle × CHECK-ID × 容差）。
2. 实现 refm：纯函数 `compute(in)->exp`，接口/拍数/valid/复位/定点写进 `refm_spec`；标 `// @refm: pure` 与 `// SPEC:`、`// CHECK-ID:` 锚点。
3. 实现 scoreboard：期望/实际双通道、统一计数、首错格式、排空与超时三条件；期望/实际都按事务对齐。
4. 写断言：每条 `assert` 有 `disable iff (!rst_n)` 与 companion `cover`；bind 放独立编译单元；失败进计数。
5. C 模型（若用）：登记 DPI 契约与接入方式（走 `model_accept` 裁决）；核对 `model_manifest.json` 的 digest/version/api 三要素齐（`VG3` 缺一阻断）；本框架不编写、不校准模型，校准材料只作外部交付信息登记。
6. golden 登记：`golden register --data … --gen … --inputs …`；容差用 `fx tol` 的 `GOLDEN_TOL`。
7. 跑 `gate <sys> --stop 7`（VG1–VG7 + golden），交 `tb_review`；把 CHECK-ID 行补进调试地图（与 `v_env` 协调文件归属）。

## 判断标准

- 每个功能点至少一种主 oracle；`none` 每行仍有兜底；checker 与 DUT 独立（不复刻/透传）。
- scb 三条件齐：输出比对、断言通过、无超时；一次比对都没有判 FAIL。
- 断言不会空过（cover 命中）；容差来自 `fx tol`，控制信号精确比较。
- C 模型 manifest 的 digest/version/api 可追溯，与运行记录一致（不查校准记录）。

## 常见错误

- refm 读 DUT 内部信号、照抄 RTL 或 `return in;`
- 用 `set_auto_predict(1)` 又接 predictor（属于 RAL 侧，也要避免）
- scoreboard 只比数据不比控制、缺失事务不判 FAIL、超时不判
- 断言只 `$display` 不进计数；没有 `disable iff`/cover
- 容差手写整数、随用例改软；golden 过期仍用
- `refm_mode=none` 无裁决号或 oracle 矩阵有空行

## 必读

- `rules/roles/v_refm.md`：本文
- `rules/refm.md`：refm/scb/断言/C 模型/容差/oracle 矩阵与 VG 闸门
- `rules/tb.md`：组件职责、连接、SVA bind、协议与锚点
- `rules/debug.md`：失败归属与调试地图用法
- `rules/templates/refm_spec.md`、`rules/templates/scb_spec.md`、`rules/templates/assert_spec.md`、`rules/templates/refm_contract.md`
- `rules/decision.md`：`model_accept` 与 refm_mode 决策

## 交付前自检

1. `refm_mode` 已登记；oracle 矩阵每功能点有主 oracle；`none` 有 D 号与兜底
2. refm 独立（无透传/无 RTL 复制）；接口/拍数/valid/复位/定点写清
3. C 模型有契约、manifest（digest/version/api 三要素齐），接入 sanity 有证据
4. scb 三条件齐、统一计数、首错含 CHECK-ID/期望/实际/seed
5. 断言有 `disable iff` 与 cover；容差来自 `fx tol`；golden 已登记且新鲜
6. `gate <sys> --stop 7` 通过；`tb_review` 记录已登记

## 返回小结字段示例

以下示例用虚构实例与示例路径，仅示意格式。

```text
refm_mode：sv_partial（时序在 SV，乘加/饱和接 C 模型 DPI）
oracle 矩阵：VP-OPMAC-001…018 全覆盖；主 scb 12 / sva 4 / c_model 2
checker：CK-001…CK-006（scb 4、断言 2）；三条件齐
C 模型：model/op_mac1/model_manifest.json（digest 7cb7…；version v1；api op_mac1_dpi）
断言：SVA-01…SVA-08，全部 disable iff + cover
容差：GOLDEN_TOL=2（`fx tol '<16,6,t>'` 输出）；控制信号精确
待点选项：refm_mode 是否由 sv_partial 升 c_model（I018，建议推迟到 V13）
自检：gate 7 通过
```
