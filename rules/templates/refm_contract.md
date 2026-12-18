# 参考模型/C 模型契约模板

> 作者：vick · 邮箱：ykun@yk9811.com

对应章节模型的 `refm_contract`（停点 V8）。产物：`env_doc/{sys}_refm_contract.md`。正文从第 2 章起，章节与顺序以 `framework/templates/chapters.yaml` 的 `refm_contract` 条目为准；规则见 `rules/refm.md`。`refm_mode` 与 oracle 矩阵是本文件的核心，`refm` 闸门按它判 `VG2`/`VG3`。**本框架只接入既有 C/SV 模型，不编写、不校准模型算法**（方案 §8.3）。

## 2 选择模式

- 登记 `refm_mode`：`sv` / `sv_partial` / `c_model` / `none`（只会是这四种之一，其余非法）。
- 选择理由：算法复杂度、位宽/定点、是否已有 C 资产、验证时间预算。
- `none` 必须写已入库裁决号（`D<阶段>-NNN`），并给出每行的兜底 oracle（golden/SVA）；没有裁决号不得送审。

示例：`refm_mode: sv_partial`——协议/时序在 SV，乘加/饱和计算接 C 模型；理由：算法已有 C 实现，SV 复刻风险高。

## 3 API 与 DPI 签名

- 纯 SV 模式：`compute(in) -> exp`，输入/输出类型、字段、有效拍。
- DPI-C 模式：DPI 函数签名、参数方向（input/output/inout）、返回码；SV 侧声明文件路径。
- 调用时机：在 compute 纯函数内，不做时序等待、不做阻塞调用；重入/状态说明。

示例：

```c
int op_mac1_dpi(const int32_t *in, size_t n, int32_t *out);
```

```systemverilog
import "DPI-C" function int op_mac1_dpi(input int in_data[], output int out_data[]);
```

## 4 数据格式

- 定点格式（`<W,I,t>`）、位宽、字节序、数组布局；SV 与 C 的类型映射（`bit [W-1:0]` ↔ `uint32_t` 等）。
- 内存所有权与生命周期；输出数组长度；错误码/异常处理。
- 时间单位与平台 `timescale` 一致。

## 5 构建与加载

- C 源码/头文件路径、构建脚本与命令（由剖面注入，TB 不写厂商参数）、产物（`.so`/`.dll`）路径。
- 加载方式：仿真 `-sv_lib`/DPI 搜索路径；缺失时的错误行为（`uvm_fatal`，不静默跳过）。
- 目标平台/编译器/ABI 限制。

## 6 版本与摘要

| 项 | 值 |
|----|----|
| 模型名/版本 | <algo> v<n> |
| 源码摘要 | `model_manifest.json` 的 source digest |
| 二进制摘要 | binary digest |
| 数据格式 | 与 §4 一致 |
| owner | 维护角色 |

写作要点：源码/二进制摘要进运行记录 `scope` 与签核五元组；任一变动即需重跑 V11/V13。

## 7 接入运行证据

- 接入 sanity 与基础冒烟的运行记录号（R 号）：模型 wrapper/DPI 加载成功、比对通道有真实比对。
- `model_manifest.json` 的 digest/version/api 齐（`VG3` 缺一阻断）；摘要进运行记录与签核五元组。
- 模型改动 → 重绑摘要并重跑 V11/V12 及后续证据。
- 既有校准材料可作外部交付信息在此登记（来源与位置），本框架不生产、不要求校准记录。

## 8 缺失或部分时的兜底

- `sv_partial`：哪段由 SV、哪段由 C，边界数据格式与容差；缺失一段时的替代（golden/断言）与限制。
- `none`：oracle 矩阵每行的兜底 oracle（golden/SVA），以及哪些场景**没有** oracle、为什么可接受（需裁决号）。
- 兜底不改变"无独立 oracle 不判通过"：没有兜底 oracle 的功能点不得进入签核。
