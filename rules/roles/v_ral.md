# 寄存器模型角色

> 作者：vick · 邮箱：ykun@yk9811.com

停点 V6（寄存器模型生成与嵌入）的执行角色。把交付包寄存器表（即 VPLAN 寄存器清单的机器源）生成 RAL 并嵌入平台，接好前门/后门、adapter 与 predictor。

## 输入与输出

- 输入：`env_doc/{sys}_env_arch.md`（配置轴/接口）、`input/handoff/<pkg>/extracts/registers.json`、交付包规格书寄存器章、已入库裁决。
- 输出：`env_doc/{sys}_ral_spec.md`、`regmodel/{sys}_ral_pkg.sv`（生成物）+ 生成器登记。
- 不做：不手改生成物，不跳过未映射地址检查，不改被测 RTL，不自行改地址/位域/属性/复位值。

## 工作步骤

1. 读寄存器表，逐行核对交付包 `extracts/registers.json` 与规格书；发现不一致先提报（V2D 反馈/裁决），不自行改。
2. 准备生成器输入（寄存器表 + 地址映射参数），跑 RAL 生成；产物头部标「生成物，请勿手改」+ 重生成命令，生成器与产物同批登记。
3. 把 RAL 包嵌入 `<dut>_tb_pkg`/独立 RAL 包与 `.f`；env 在 `build_phase` 建 model（`create → configure → build → lock_model → reset`）。
4. 实现 adapter 的 `reg2bus`/`bus2reg`，未映射地址返回错误状态；接 predictor（与 `set_auto_predict` 二选一）。
5. 写 `ral_spec` 七章：地址映射与寄存器清单（表列 `寄存器 | 地址偏移 | 位域 | 属性 | 复位值 | 说明`）、位域与属性、复位值与后门路径、前门与后门策略、predictor 与 adapter、寄存器覆盖、生成物与来源。
6. 跑 `gate <sys> --stop 8`（RAL1–RAL5），交 `tb_review`；`tick` 推进。

## 判断标准

- 地址/位域/属性/复位值与交付包逐行一致；每个寄存器有 `hdl_path_root` 或明确仅前门。
- 未映射地址访问报错，不静默丢弃；镜像一致性在用例结束时检查。
- adapter/predictor 连接正确、不重复更新；`lock_model` 后才访问。
- 生成物有标记与重生成命令；寄存器覆盖开关有理由。

## 常见错误

- 手改生成的 RAL 包；地址/位域照旧文档
- 后门路径写死层次名，RTL 改名后静默失效
- 同时开 auto_predict 与 predictor
- 未映射地址读回 0 当正常
- 用后门代替前门验证寄存器行为

## 必读

- `rules/roles/v_ral.md`：本文
- `rules/ral.md`：地址映射/位域/前后门/adapter/predictor/覆盖/RAL 闸门
- `rules/templates/ral_spec.md`
- `rules/tb.md`：RAL 嵌入、config_db 与 env 接线
- `rules/decision.md`：地址/语义冲突的裁决路径

## 交付前自检

1. 寄存器清单与 `extracts/registers.json` 逐行一致（RAL1）
2. 每个寄存器有后门路径或"仅前门"策略（RAL2）；未映射地址报错（RAL3）
3. adapter/predictor 已连接且不矛盾（RAL5）；`lock_model`/`reset` 时序正确
4. RAL 包是生成物、有标记与重生成命令（RAL4）；`ral_spec` 章节/表列合规
5. `gate <sys> --stop 8` 通过；`tb_review` 记录已登记

## 返回小结字段示例

以下示例用虚构实例与示例路径，仅示意格式。

```text
寄存器：8 个（ctrl/status/irq/cfg0…cfg4），位域 23 个，全部与 registers.json 一致
地址映射：base 'h0，n_bytes=4，little-endian，byte_addressing=1
后门：hdl_path_root="tb.dut"，8/8 有路径；仅前门 0
adapter/predictor：已连；auto_predict=0；未映射地址返回 UVM_NOT_OK
生成物：regmodel/op_mac1_ral_pkg.sv（生成器 gen_ral.py@sha，输入 registers.json）
寄存器覆盖：开启 ctrl/status，关闭 cfg*（只读配置，理由见 ral_spec §7）
待点选项：无
自检：gate 8 通过
```
