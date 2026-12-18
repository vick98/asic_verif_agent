# 环境架构

> 作者：vick · 邮箱：ykun@yk9811.com

停点 V4（UVM 环境架构与平台骨架）的规则。环境架构回答"平台长什么样、怎么和 DUT 连、拿什么判通过、什么配置轴要覆盖"，是 V4 骨架、V7 配置驱动与组件、V6 RAL、V9 覆盖率、V10 基础用例的共同上游。产物：`env_doc/{sys}_env_arch.md`（V2）；`env_doc/{dut}_agent_spec.md` 在 V2 出初稿、V7 定稿。章节与表列见 `framework/templates/chapters.yaml`，模板见 `rules/templates/env_arch.md`、`agent_spec.md`。

## DUT 顶层与层次

- 写清 DUT 名、`scope: sys|module`、顶层端口与层次（子模块清单到组件可引用的粒度），并给出交付包来源（`extracts/ports.json`、`spec_doc` 章节、`plan_doc` 模块划分）。
- 端口表列固定为 `名字 | 方向 | 位宽 | 时钟域 | 说明 | 来源`；名字/方向/位宽/时钟域必须与交付包 `extracts/ports.json` 一致（`VA1`），说明列写采样/驱动语义，来源列写包 id + 章节或 `A001`。
- 观测点：哪些内部节点可观测（白盒探针/断言层次）、哪些只能看端口；门级不可用的层次引用要标注（V15 不得依赖）。

## 环境划分

| 项 | 内容 |
|----|------|
| env 数量与层次 | 顶层 env 下挂哪些子 env/agent；每层的职责边界 |
| agent 清单 | 名字、主动/被动（`UVM_ACTIVE`/`UVM_PASSIVE`）、负责的接口、复用来源（自研/VIP）、覆盖点 |
| 驱动/采样角色 | 谁驱动 DUT 输入、谁采样输出、谁产生时钟复位、谁持有 objection（只能是 test） |
| 组件连接 | driver→refm 广播、refm→scb 期望、monitor→scb/cov 实际；连接在 `connect_phase` |
| 与开发框架边界 | 哪些是交付包只读输入、哪些是验证侧新造；不复用开发框架的 `tb_common`（本框架公共层为 `tb_uvm_common/`） |

- 环境划分按接口与时钟域，不按文档章节；一个主动 agent 只驱动一组同源接口，被动 agent 只采样。
- 每个功能点必须能落到某个 env/agent（`VA2`）：vplan 的"模块"列与 agent 清单能对应上。
- 配置轴（模式/位宽/参数/寄存器组合）单独列，与寄存器/参数来源对应（`VA4`）；轴取值组合数决定用例规划与覆盖 bin。

## 接口与连接

- 连接表五列：`源 | 目标 | 位宽 | 时钟域 | 说明`，盖住端口表每个端口；无悬空、两端位宽一致；不一致必须提报，不得静默截断。
- interface 与 DUT 端口一一对应（`rules/tb.md`）；virtual interface 经 `config_db` 由 `sim_top` 下发，路径写进本文与调试地图。
- 时钟复位与 DUT 的连接、DFT tie-off（门级用）在这里写清；`sim_top` 的例化骨架在 V4 回填本文的连接表。

## 配置与寄存器

- 配置轴表：`配置项 | 来源（交付包章节/D 号） | 默认值 | 合法域 | 非法值/越界行为 | 对应寄存器/参数 | 覆盖 bin`。
- 与 RAL 的对应：每个配置项落到哪个寄存器/字段（V6 的 `ral_spec` 寄存器表），后门路径是否可写；配置类（`*_tb_cfg.svh`）字段与配置轴一一对应。
- 配置的合法性由约束与断言双重把关：合法域进随机约束（V5 公共约束），非法值进错误注入用例（V10 基础用例/迭代）与 SVA（V8）。

## 通过准则

- 表列：`功能点 | 通过准则（checker 名） | 判据来源 | 采样/比对时机 | 失败归属`。每条准则必须落到具体 CHECK-ID/断言名/golden 文件/C 函数（`VA3`），不能写"功能正确"。
- 平台级通过条件写三层：单用例（`RESULT : PASS` 且 `Total checks > 0`）、批次（`cases_run = 用例数 × seed 数`、无 crash）、签核（全量回归 + 覆盖率 + GLS 结论）。
- 容差口径写"数据按 `fx tol` 的 `GOLDEN_TOL` 比较、控制信号精确比较"，具体数值在 V8 的 scb/refm 规格里。

## 时钟复位与超时

| 项 | 口径 |
|----|------|
| 时钟 | 公共时钟复位接口内嵌生成，周期宏；多时钟每时钟一实例；TB 不生成派生时钟 |
| 复位 | `sim_top` 统一序列（≥3 周期低电平 → 释放 → 等 1 周期）；用例经 vif 等待，不自造 |
| 超时 | 全局 `uvm_root::set_timeout` + 平台 watchdog 两层；超时判 FAIL；wall 上限在剖面 |
| 复位中途 | 需要中途复位的用例走公共 `do_reset()` sequence，并在用例规划里登记 |
| 门级 | SDF 反标后时钟周期不变；时序检查开关由剖面控制（`rules/gls.md`） |

## 覆盖率目标

- 按功能点/风险分级写目标（高风险 bin 必须闭合，低风险可归因豁免）；代码覆盖四项给目标值（只能上调，`rules/cov.md`）；断言覆盖与寄存器覆盖单列。
- 覆盖目标与 `cov_doc/{sys}_cov_plan.md` 同源：本文给目标与分级，V9 把它落成 `cov_map.yaml` 与 covergroup。
- 允许的豁免要有理由与到期里程碑；无 D 号的豁免无效。

## 回归与签核准则

- 回归分层：全部基础用例冒烟（V12）、每夜全量（V13 迭代 active 集）、长随机（多 seed、无波形低打印）、GLS 子集（V15）；每层的用例范围、seed 数、日志/波形、并行度写清（细则在 `regress_doc/{sys}_regress_plan.md`）。
- 签核准则：vplan 闭合（或逐项豁免）、全量回归绑定冻结 RTL/网表、功能覆盖闭合/归因、断言零失败、GLS 结论、冻结五元组齐（`rules/signoff.md`）。
- 本文只写准则，具体阈值与命令在覆盖率计划、回归计划与工具剖面里；数值不在本文手算。

## agent 规格的写法

`env_doc/{dut}_agent_spec.md` 是单个 agent 的实现规格（V7 写），章节：职责与边界、接口与时钟域、事务与序列、驱动时序、监视采样点、配置参数、错误注入、覆盖点、组件连接。

| 章 | 写法要点 |
|----|----------|
| 职责与边界 | 驱动哪组端口、采样哪组、与哪些组件连接；不做什么（不持 objection、不写 factory override） |
| 接口与时钟域 | vif 类型与 `config_db` 路径、时钟/复位、采样沿与 skew |
| 事务与序列 | item 字段与语义（激励/期望/采集三类分开）、sequence 分层（item 默认分布、场景 `with`、test 开关） |
| 驱动时序 | 每拍/每 N 拍、valid/ready 握手、背压、idle 填充；与规格书节拍一致，写 `// SPEC:` 锚点 |
| 监视采样点 | `cb_mon`、采样窗口（复位/排空不采）、`m_watch` 标记；与 scoreboard 同窗口 |
| 配置参数 | cfg 字段、来源（配置轴/裁决）、默认值、合法域 |
| 错误注入 | 注入点、注入方式（factory override/错误 item）、期望响应、对应功能点与用例 |
| 覆盖点 | 该 agent 的 coverpoint/cross 与 `COV-ID`，与 `cov_map.yaml` 一致 |
| 组件连接 | analysis port/export 连接、sequencer 端口、predictor 连接；与 env_arch 连接表一致 |

## 闸门

V4：`docs`（S1/S2/S6/S7）、`tbstruct`、`vspec`（VA1–VA5）。VA1 端口与交付包不一致；VA2 功能点无 env/agent 归属；VA3 通过准则落不到 check；VA4 配置轴与寄存器/参数不对应；VA5 DUT 层次/观测点与规格不一致。V7 的 agent 规格按 `refm` 闸门与 `tb_review` 审。

## 常见错误

- 端口表照抄旧文档，不与交付包 `extracts/ports.json` 对
- agent 清单按文档章节划分，不按接口/时钟域；一根总线拆成多个 agent 或无关接口合并
- 通过准则写"看波形确认"，不落到 checker
- 配置轴漏模式组合，V9 覆盖率目标拍脑袋
- 时钟复位各自为政：用例、agent、sim_top 各写一套

## 交付前自检

1. DUT 层次/端口表与交付包一致（`VA1`）；每个功能点有 env/agent 归属（`VA2`）
2. env/agent 主动被动、组件连接、config_db 路径、时钟域齐全
3. 配置轴有来源/默认值/合法域/非法行为/寄存器对应（`VA4`）；通过准则落到具体 check（`VA3`）
4. 时钟复位超时统一走公共层，无自研
5. 覆盖率目标与回归/签核准则可执行、可追溯
6. `gate <sys> --stop 2` 通过；V2 独立审查记录已登记
