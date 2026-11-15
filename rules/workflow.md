# 端到端流程与命令速查

> 作者：vick · 邮箱：ykun@yk9811.com

本文件是验证实例 V1–V16 的一页索引，给主持者与角色快速定位；细则以各域规则与 `rules/steps.md` 为准。停点表、动作策略表以 `framework/flow_model.yaml` 为唯一事实源，`AGENTS.md` 与 `rules/steps.md` 由 `hosts` 生成。

## 流程总览

```text
V1 验证输入与功能点拆解 ──┐
V2 验证方案与环境架构   ├─ MV1 验证方案确认（点选，阻塞 V4）
V3 用例规划与追溯矩阵 ──┘
V4 平台骨架与 IO/连线 ──┐
V5 随机约束输入与确认   │
V6 随机约束实现         │
V7 组件实现与参考/比对/断言 ├─ MV2 平台冻结（点选，阻塞 V12）
V8 寄存器模型生成与嵌入  │
V9 覆盖率计划与模型     │
V10 用例编写            │
V11 平台自测（pre-RTL）─┘
V12 冒烟与平台准入 ──┐
V13 回归与缺陷闭环   ├─ MV3 验证签核放行（终端照抄）
V14 覆盖率收集与增强 │
V15 网表仿真（GLS）  │
V16 验证签核        ─┘
```

- 依赖与并行：V1→V2→V3 串行；V4 在 MV1 后启动。V5 只依赖 V3（V6 依赖 V5）、V8 只依赖 V2、V9 依赖 V1+V3，三者都不依赖 V4，可在 V3 定稿后并行（同批 ≤3）；V7 依赖 V2+V4；V10 需要 V4/V6/V7/V8/V9 全部完成；V11 收口 MV2；V12 需要 rtl 级交付包；V15 需要 signoff 级包。回边（不改变拓扑，靠重跑实现）：V14→V10（补用例）/V6（补约束）；V13→V7/V8（平台修复）。
- 交付包级别：handoff 闸门只在停点 1（plan）/12（rtl）/15（signoff）声明，其余停点不做交付包分档。

## 每个停点的动作

| 停点 | 角色 | 主要命令 | 产物 |
|------|------|----------|------|
| V1 | `v_plan` | `package <sys> check`、`gate --stop 1`、`review record --stop 1` | `input/{sys}_input.md`、`vplan_doc/{sys}_vplan.md` |
| V2 | `v_plan` | `gate --stop 2`、`review record --stop 2` | `env_doc/{sys}_env_arch.md` |
| V3 | `v_plan` | `gate --stop 3`、`review record --stop 3` | `vplan_doc/{sys}_case_plan.md`、`_trace_matrix.md` |
| V4 | `v_env` | `tb-gen`、`run sim --compile-only`、`gate --stop 4` | `testbench/{dut}/` 骨架 |
| V5 | `v_rand` | `gate --stop 5`、`decision commit --from …`（约束确认） | `vplan_doc/{sys}_rand_input.md` |
| V6 | `v_rand` | `gate --stop 6`、`review record --stop 6` | `testbench/{dut}/rand/`、`_rand_spec.md` |
| V7 | `v_refm` | `golden register`、`gate --stop 7`；C 模型校准由 refm 闸门读 `model_manifest.json` 核对 | `env_doc/{dut}_*.md`、`comp/`、`model/` |
| V8 | `v_ral` | RAL 生成、`gate --stop 8` | `regmodel/`、`env_doc/{sys}_ral_spec.md` |
| V9 | `v_cov` | `gate --stop 9`、`review record --stop 9` | `cov_doc/`、`testbench/{dut}/cov/` |
| V10 | `v_env` | `gate --stop 10`、`run sim --dry-run` | `testbench/{dut}/tc/` |
| V11 | `v_regress` | `run selftest --sys <sys>`、`gate --stop 11`、`milestone show --id MV2`、`milestone confirm --id MV2` | `evidence/{sys}_tb_selftest.md`、`debug_doc/{sys}_tb_debug_map.md` |
| V12 | `v_regress` | `run smoke --sys <sys>`、`gate --stop 12` | `evidence/{sys}_smoke_report.md` |
| V13 | `v_regress` | `run regression --sys <sys> --detach`、`run wait`、`case record/replay`、`gate --stop 13` | `regress_doc/{sys}_regress_plan.md`、`evidence/{sys}_regress_report.md` |
| V14 | `v_cov` | `run coverage --sys <sys>`（merge）、`gate --stop 14` | `evidence/{sys}_cov_report.md` |
| V15 | `v_gls` | `run gls --sys <sys>`、`gate --stop 15` | `regress_doc/{sys}_gls_plan.md`、`evidence/{sys}_gls_report.md` |
| V16 | `v_signoff` | `gate --stop 16`、`review record --stop 16`、`milestone show/confirm --id MV3` | `signoff/{sys}_verif_signoff.md`、`milestone_notes/MV3.md` |

## 命令速查

```text
# 状态与流转
python3 script/framework.py status <sys> [--brief]
python3 script/framework.py tick <sys>
python3 script/framework.py advance <sys> --stop N --to 进行中
python3 script/framework.py gate <sys> --stop N
python3 script/framework.py trace <sys> --write  # 原子重生成追溯矩阵，生成后勿手改
python3 script/framework.py hosts

# 交付包
python3 script/framework.py package <sys> check
python3 script/framework.py package <sys> show --package <包目录>
python3 script/framework.py package <sys> import --package <包目录> [--scope module --dut <dut>]

# 裁决 / 问题 / 事项
python3 script/framework.py problem <sys> add --kind 待裁决 --options "A|B" --stop N --text "..."
python3 script/framework.py problem <sys> defer --id I00x --until <停点号|MV1|MV2|MV3> --reason "..."
python3 script/framework.py decision <sys> commit --from I00x --pick A --kind 方向
python3 script/framework.py decision <sys> commit --kind 记录 --content "..." --stop N
python3 script/framework.py item <sys> open --kind 调试 --side <side> --text "..."
python3 script/framework.py item <sys> set --id M0xx --text "..." --evidence <R号|路径>
python3 script/framework.py item <sys> end --id M0xx [--level L0..L3] [--sync "<回修章>"] [--decision <D号>]
python3 script/framework.py waive <sys> add --rule COV --where <位置> --decision <D号>

# 运行与调试
python3 script/framework.py run sim --sys <sys> [--scenario sys] [--seeds N] [--detach]
python3 script/framework.py run selftest --sys <sys> [--detach]
python3 script/framework.py run smoke --sys <sys>
python3 script/framework.py run coverage --sys <sys> [--detach]
python3 script/framework.py run gls --sys <sys> [--detach]
python3 script/framework.py run jobs [--sys <sys>]
python3 script/framework.py run wait --job <作业号>
python3 script/framework.py dbg <sys> signals|waves|wave|extract|npi trace ...
python3 script/framework.py fx tol '<W,I,t>'

# 审查 / 里程碑 / 小结
python3 script/framework.py review <sys> record --stop N --author <派工号> --reviewer <派工号> --report report/<文件>.md
python3 script/framework.py review <sys> archive --stop N --report report/<文件>.md --reason "处置结论"
python3 script/framework.py milestone <sys> show --id MV1|MV2|MV3
python3 script/framework.py milestone <sys> confirm --id MV1|MV2 --pick 通过
python3 script/framework.py milestone <sys> confirm --id MV3 --confirm "确认 <sys> 验证签核放行（MV3）通过"
python3 script/framework.py summary <sys> add --text "..."
```

命令面以 `python3 script/framework.py --help` 为准；C 模型不设独立命令（E7 未实现），校准由 refm 闸门读 `model_manifest.json` 核对；规则只写判据不写厂商参数。

## 每轮收尾

1. `tick <sys>`，按"智能体下一步可做的工作 / 等待开发者的事项"两张清单行动。
2. 更新 `summary add` 与 `handoff set`（恢复入口）；停点完成或里程碑通过后的 git 快照由主持者自动提交。
3. 检查在途调试事项、未关闭阻断、待裁决问题是否都需要报开发者（出现即报、不攒批）。
