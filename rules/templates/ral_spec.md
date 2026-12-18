# RAL 规格模板

> 作者：vick · 邮箱：ykun@yk9811.com

对应章节模型的 `ral_spec`（停点 V6）。产物：`env_doc/{sys}_ral_spec.md`，生成物在 `regmodel/`。正文从第 2 章起，章节与顺序以 `framework/templates/chapters.yaml` 的 `ral_spec` 条目为准；规则见 `rules/ral.md`，交付前自检见 `rules/roles/v_ral.md`。

## 2 地址映射与寄存器清单

- 基地址、地址宽度、字节/字寻址（`byte_addressing`）、数据宽度、endianness、子块/子 map 偏移。
- 寄存器表列固定为 `寄存器 | 地址偏移 | 位域 | 属性 | 复位值 | 说明`（与 `chapters.yaml` 的 `columns:` 一致），必须与交付包 `extracts/registers.json` 逐行一致（`RAL1`）。

| 寄存器 | 地址偏移 | 位域 | 属性 | 复位值 | 说明 |
|--------|----------|------|------|--------|------|
| CTRL | 0x00 | [1:0] mode | RW | 0x0 | 工作模式，保留 2'b11 |
| CTRL | 0x00 | [15:8] len | RW | 0x08 | 包长 1–64 |
| STATUS | 0x04 | [0] busy | RO | 0x0 | 忙标志 |
| IRQ | 0x08 | [0] done | W1C | 0x0 | 完成中断 |

写作要点：每行一个位域（保留位也占行）；地址偏移相对 map base；说明写读回/副作用行为；与 `registers.json` 不一致先提报。

## 3 位域与属性

| 位域 | 属性 | 位宽 | 复位值 | 读回行为 | 访问约束 |
|------|------|------|--------|----------|----------|
| mode | RW | 2 | 0 | 原值 | 2'b11 非法，写入后状态保持 |
| len | RW | 8 | 8 | 原值 | 1–64，越界截断/忽略（按规格） |
| busy | RO | 1 | 0 | 实时状态 | 写忽略 |
| done | W1C | 1 | 0 | 写 1 清零 | 写 0 无影响 |

写作要点：`volatile`/`rand` 标记给理由；有副作用的字段单列；属性与规格逐条一致。

## 4 复位值与后门路径

| 寄存器 | 复位值来源 | 后门路径（`hdl_path_root`） | 后门可用（RTL/门级） |
|--------|------------|-----------------------------|----------------------|
| CTRL | spec §6 | `tb.dut.u_ctrl.ctrl_r` | RTL 可用；门级依赖层次保留 |
| STATUS | spec §6 | `tb.dut.u_status.status_r` | RTL 可用；门级不可观测则仅前门 |

写作要点：后门路径来自交付包层次；门级不可用的要标注（V15 不依赖）；复位值不猜。

## 5 前门与后门策略

- 前门：走总线 sequence/adapter，是寄存器功能验证默认路径；哪些用例必须前门。
- 后门：用于初始化/检查（预载、配置回读），列出使用场景与限制；不得用后门绕过本该前门验证的行为。
- 镜像检查：用例结束 `mirror(status, UVM_CHECK)`；聚合 test 每用例前 `reset()`。
- `set_auto_predict` 与 predictor 只取其一，写清取哪个。

## 6 predictor 与 adapter

- adapter：`supports_byte_enable`/`provides_responses`；`reg2bus`/`bus2reg` 字段映射；未映射地址返回 `UVM_NOT_OK`（`RAL3`）。
- predictor：`uvm_reg_predictor#(bus_item)` 订阅 monitor `mon_ap`；连接在 env `connect_phase`（`RAL5`）。
- model 构建顺序：`create → configure → build → lock_model → reset`；句柄传递方式。

## 7 寄存器覆盖

| 寄存器/字段 | 覆盖开关 | 理由 | 覆盖 bin |
|-------------|----------|------|----------|
| CTRL.mode/len | 开 | 配置组合是验证重点 | cg_reg.ctrl.* |
| IRQ.done | 开 | W1C 行为需覆盖 | cg_reg.irq.done |
| STATUS.busy | 关 | 只读状态，由功能覆盖覆盖 | — |

写作要点：寄存器覆盖单列，不混功能覆盖；关闭需理由；与 `cov_map.yaml` 命名一致。

## 8 生成物与来源

- 生成器路径/版本、输入寄存器表路径与摘要、生成时间、重生成命令。
- `regmodel/{sys}_ral_pkg.sv` 头部标「生成物，请勿手改」；人工补充部分（若有）写在哪、为什么不能生成（`RAL4`）。
- 改寄存器表 → 重生成 → 指纹变化 → V6 退回并级联。
