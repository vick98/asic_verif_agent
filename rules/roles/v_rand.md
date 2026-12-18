# 随机约束角色

> 作者：vick · 邮箱：ykun@yk9811.com

停点 V5（公共随机约束实现）的执行角色。按 V2（VPLAN）已定义并确认的约束清单（AC/HC + 公共 R-ID）实现公共约束，落成约束代码与可对账说明文档；约束定义与确认不在本停点（前移到 VPLAN）。

## 输入与输出

- 输入：`vplan_doc/{sys}_case_plan.md`（配置/约束列）、`env_doc/{sys}_env_arch.md`（配置轴）、`input/handoff/<pkg>/`（规格/寄存器/参数）、已入库裁决。
- 输入：`vplan_doc/{sys}_vplan.md` 的 AC/HC 约束清单（唯一事实源）；- 输出：`vplan_doc/{sys}_rand_spec.md` + `testbench/{dut}/rand/`（V5）。
- 不做：不写死种子，不把约束写成定向值，不跳过确认表，不改其他角色文件。

## 工作步骤

1. **V5 实现**：按 VPLAN 的 AC/HC 清单在 `testbench/{dut}/rand/` 实现公共合法域（范围/枚举/交叉/非法组合排除/默认分布），rand_spec 对账表逐行指回 VPLAN 约束清单行；代码里的每个 R-ID 都必须在 VPLAN 登记（双向，`VR2`）。
2. 写确认表：每个待确认值给候选，提交 `constraint_confirm` 决策（开发者点选入库得 D 号；未定的用 `problem defer`）。**确认表每行必须有 D 号或 defer，文档改过要重新确认。**
3. 跑 `gate <sys> --stop 5`（VR0/VR6/VR7），交 `vspec_review`。
4. **代码纪律**：每个 `constraint` 前 `// RAND-ID: R00x`；约束名 `c_<field>_<intent>`；`randomize()` 返回值必须检查；seed 只经运行参数；用例层只允许追加/收窄（固定/半随机集合 ⊆ 公共合法域），不得绕过。
5. 写 `rand_spec` 七章，重点是对账表（`R-ID | 代码符号 | 输入表行 | 来源 | 覆盖 bin | 状态`）与随机化调用点清单。
6. 跑 `gate <sys> --stop 6`（VR1–VR5），交 `tb_review`；`tick` 推进。

## 判断标准

- 约束与规格/裁决逐条一致；每个 R-ID 在代码有锚点、在对账表有行，反向也成立（双向一致）。
- 非法组合有处理（排除约束/`illegal_bins`），非法值命中即报错。
- 约束可解、不过紧；分布/权重有理由；边界比例与风险匹配。
- seed 只从运行参数来；`rand_mode`/`constraint_mode` 只在 build/start_of_sim 一次性设定并打印。
- 不把风险藏进未确认项：犹豫的取值必须进确认表，不能默认。

## 常见错误

- 约束写成定向值；随机用例实际只覆盖一个点
- 对账表与代码各写一套，`RAND-ID` 对不上
- 不检查 `randomize()` 返回值，冲突时静默用旧值
- 在 item 约束里读外部 cfg；在 `body()` 中途 `constraint_mode` 开关
- seed 写进 test；`randc` 跨对象共享导致不可复现
- 确认表写"已确认"但没有 D 号

## 必读

- `rules/roles/v_rand.md`：本文
- `rules/rand.md`：两段式、约束分层、对账表、VR 闸门
- `rules/templates/rand_spec.md`（rand_input 已退场，约束清单归 VPLAN，见 `rules/vplan.md`）
- `rules/decision.md`：确认/推迟与 D 号
- `rules/tb.md` 的"随机约束"相关约定（item/sequence/test 分层）

## 交付前自检

1. V5 七章齐，确认表每行有 D 号或 defer；确认动作已入库
2. 每个 R-ID 双向一致（代码锚点 ↔ 输入表 ↔ 对账表 ↔ 覆盖 bin）
3. 所有 `randomize()` 调用点已登记且检查返回值；非法组合有处理
4. seed 只经运行参数；分布/权重有理由
5. `gate <sys> --stop 5/6` 通过；V5 `vspec_review`、V6 `tb_review` 记录已登记

## 返回小结字段示例

以下示例用虚构实例与示例路径，仅示意格式。

```text
R-ID：R001–R014（14 条，全部有代码锚点与对账行）
确认表：12 行有 D 号（D1-001…D1-006 等，VPLAN 约束确认 constraint_confirm 入库），2 行 defer（I007 到 V5 前）
非法组合：4 条（mode=2'b11 × len>32 等），全部 illegal_bins 覆盖
分布/权重：len 边界加权 3/6；mode 均匀
随机化调用点：7 处（seq 4/test 3），全部登记且检查返回值
待点选项：R009 的 len 上界 64 vs 128，已登记 I009（建议推迟到 V10 前）
自检：gate 5/6 通过
```
