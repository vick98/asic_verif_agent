# 参考模型规格模板

> 作者：vick · 邮箱：ykun@yk9811.com

对应章节模型的 `refm_spec`（停点 V8）。产物：`env_doc/{dut}_refm_spec.md`。正文从第 2 章起，章节与顺序以 `framework/templates/chapters.yaml` 的 `refm_spec` 条目为准；规则见 `rules/refm.md`，交付前自检见 `rules/roles/v_refm.md`。

## 2 模型范围与算法

- 模型覆盖哪些功能点/算法节点；不覆盖哪些（交给 golden/SVA/C 模型）。
- 算法步骤与规格章节对应（`// SPEC:` 锚点）；定点/舍入/饱和口径来自 `fx` 或规格原值。
- 独立性声明：按规格独立实现，不复刻 RTL、不读 DUT 内部信号、不透传（`VG7`）。

示例：覆盖 VP-<MOD>-001/002 的乘加与饱和；协议握手交给 SVA；输入/输出/拍数与 DUT 端口语义一致。

## 3 接口契约

| 项 | 内容 |
|----|------|
| 输入 | `<dut>_item`（字段/语义/有效拍） |
| 输出 | 期望 `<dut>_item`（字段/语义） |
| 拍数/valid | 端口到端口 N 拍；valid/ready 语义；是否允许停顿 |
| 复位 | 复位条件、复位值、initial 值 |
| 调用方式 | `compute(in) -> exp` 纯函数，`// @refm: pure` |

写作要点：输入/输出/拍数/valid 必须能让 scb 按事务配对；不做时序等待。

## 4 定点与容差

- 每个中间量/输出的定点格式（`<W,I,t>`），与 `fx` 输出一致；移位/舍入/饱和规则。
- 容差只用 `fx tol` 的 `GOLDEN_TOL`；控制信号精确比较；比较前按位宽截取。
- 与 C 模型/golden 的容差是否一致，差异解释写清。

示例：输出 `<16,6,t>`；`GOLDEN_TOL=2`（`fx tol '<16,6,t>'` 输出）；中间累加 `<32,16,t>`。

## 5 状态与复位

- 有状态时：状态变量、更新条件、复位值、跨用例是否需要复位；无状态明确写"无状态纯函数"。
- 复位与 scoreboard/覆盖率的复位口径一致；聚合 test 每用例前复位。

## 6 与 C 模型或 golden 关系

- `refm_mode`：`sv` / `sv_partial` / `c_model` / `none`（与 `refm_contract` 一致）。
- 与 C 模型的分工边界（谁算哪段、谁管时序）、与 golden 向量的关系（抽查/兜底；本框架不校准模型，校准材料只作外部交付信息登记）。
- `none` 时写已入库裁决号与兜底 oracle（golden/SVA）。

## 7 自检与校准

- 自检：已知输入-输出对（手算/规格例子）逐条跑通；边界值、复位值、饱和点各至少一例。
- 自检与交叉核对：refm/golden/C 模型同一输入比对差异 ≤ 容差；C 模型接入 sanity（wrapper 加载、比对通道真实比对，`VG3` 只查 manifest 的 digest/version/api）。
- 与 `selftest` 的 ST-09 交叉核对对应：refm vs golden/C 模型差异有解释。

示例：交叉核对向量 200 条，200/200 一致；边界例子 8 条，全部一致。

## 8 版本与登记

| 项 | 内容 |
|----|------|
| 模型版本/摘要 | `model_manifest.json` 的 source/binary digest |
| 生成/依赖 | 生成脚本、第三方库、工具版本 |
| owner | 维护角色 |
| 变更触发 | 模型改动 → 摘要变 → V8 退回并重绑 V11/V12 及后续证据 |
