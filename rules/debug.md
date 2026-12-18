# 调试

> 作者：vick · 邮箱：ykun@yk9811.com

验证侧调试规则。仿真失败、断言失败、覆盖率洞或 GLS 异常时按本文顺序定位：**先日志、再复现、再波形、后改**，结论落到文档与事项后再决定改哪一边（rtl/refm/env/tb/spec/constraint/golden/vplan）。调试顺序固定，不允许跳过日志直接开波形。

## 先读说明书，再读源码

平台代码的"说明书"是 `debug_doc/{sys}_tb_debug_map.md`（质量要求见 `rules/tb.md` 与模板 `rules/templates/tb_debug_map.md`）。接到失败先做三步：

1. 读地图的 **调试入口与分诊树** 与对应 **CHECK-ID 行**：期望来源、实际来源、比对时机、容差、首次错误格式、常见误报。
2. 读该 CHECK-ID 对应的规格章节（`// SPEC:` 锚点指向的 `env_doc/` 章节）。
3. 以上还不够才读源码；返回小结必须带 `file:line` 与规格章节锚点。

地图没覆盖到的失败先补地图再排查——否则下一次还得从源码猜。

## 先看日志

1. 看 `RESULT : FAIL` 行与 `[SCOREBOARD SUMMARY]` 的 Total checks / PASS / FAIL / UVM_ERROR；一次比对都没有也判 FAIL。
2. 看日志里第一条 `TB_ERROR`（`uvm_error`）：它带着用例名、CHECK-ID 与比对点。
3. 日志已经指出用例名与比较点时，不要先打开波形。
4. `RESULT : FAIL` 但一条 `TB_ERROR` 都没有，说明卡在流程、超时或 objection：看 `[CASE_START]`/`[CASE_END]` 是否配对、是否有 `TIMEOUT`/`UVM_FATAL`、有没有 `SEED_CRASH`。
5. 逐 seed 对比：换 seed 才失败的是激励/约束覆盖问题；固定 seed 必失败的是设计、参考模型或平台问题。
6. 判定只认记分板汇总行；进程退出码不作通过依据。失败摘要必须在 `report_phase` 用 `UVM_LOW` 打印，保证任何 verbosity 下可见。

## 先复现

- 记下能复现的最小命令：场景（`sys`/`selftest`/`regression`/`gls`）、DUT、用例名、seed、关键配置。运行参数由 `run` 承载，命令原样贴进事项或小结。
- 复现不了的结论不算结论：先找稳定复现条件，或明确写成"偶发，未定位"并升级。
- 缩小范围从 `run sim --sys <sys> --tc <用例> --seed <seed>` 单用例开始，再回到全量回归；单用例都失败时按顺序干扰或跨 seed 状态污染查。
- 平台自测/骨架用例带骨架标记或 `TB_ERROR("骨架未填写")`，看到它是用例还没填，不是设计缺陷。

## 波形与设计查询

进入波形一步时默认走 `dbg` 系列（EDA MCP 观察面，经 SSH 调远端 `eda-mcp`；波形渲染规则见 `rules/waveform.md`）：

1. **先看有什么**：`dbg <sys> signals` / `dbg <sys> waves` 列出可用信号与波形，按调试地图的 `// DBG:` 关键信号清单取，不临时猜信号名。
2. **看节拍**：`dbg <sys> wave --case N -s <信号>... -t 0ns -c 16` 生成 WaveDrom JSON（落 `<sys>/work/dbg/`）。顺序：时钟与复位是否如期 → 握手（valid/ready）是否按规格节拍 → 数据是不是第一拍就错。
3. **查驱动**：信号值不对时，先 `dbg <sys> npi trace <信号全路径>` 看 elaboration 后的真实驱动与负载，再读源码。
4. **整帧比对**：用 `dbg <sys> extract --case N --clock <clk> --valid <信号> --node <节点名>=<层次路径>...` 从 FSDB 按时钟沿、经 valid 门控逐拍导出节点序列（不抽稀），与 `fx`/`fx tol` 复算或参考模型对点。**这条取代"往 TB 里插探针"作为默认做法**——调试不改 TB。
5. **证据挂事项**：导出文件用 `item <sys> set --id <M号> --text "<当前做法>" --evidence <路径或R号> [--evidence-span <起>-<止>]` 挂到调试事项上；结论写进 `--text`，`item end` 时证据一并进事件日志。`dbg` 系列不写 `state.json`。
6. **FSDB 两个坑**（剖面已带）：编译要 `+nolibcell`，否则 DUT 子树整棵缺失且不报错；PLI 链接要 `-fno-lto`。自检：`dbg signals` 列出的 DUT 层次信号数应与同一份 VCD 的 `$var` 条数一致。

## 证据结构化约定

证据条目按 `{kind, path, span, hash}` 落进调试事项（引擎在 `item set` 时计算与写入，`state.json` 仍只经引擎命令改动）：

- `kind`：`file`（存在的文件，引擎算 sha256）/ `run`（R 号运行记录，整条即证据）/ `ref`（其他引用，如尚未生成的路径——照常记字符串，不虚构哈希）。
- `path`：相对验证实例的路径，或 R 号；`span`：`[起行, 止行]`（1-based 闭区间，可缺省）；`hash`：文件型证据的 sha256（引擎计算，不手填、不抄日志里来路不明的哈希）。
- 用法：`item <sys> set --id <M号> --text "<当前做法>" --evidence <路径或R号> --evidence-span <起>-<止>`。`--evidence-span` 可重复：裸区间 `<起>-<止>` 套用本次给的文件型证据；`<路径>:<起>-<止>` 给指定证据标区间。R 号不按行取证据（整条 R 号就是证据）。
- 挂 `dbg extract`/波形导出、日志文件等文件型证据时**必须带 span**（只挂全文件不给行区间，等于让下一个排查的人重读整个文件）；一两条关键行 + sha256 才能锚定"当时看到的就是这份文件的这一段"。

## 反幻觉条款

1. **空结果≠通过**：日志里没有 `TB_ERROR`、回归 0 条用例、覆盖率没有数据、`dbg` 查询返回空——都按"数据缺失/索引或范围问题"处理并在事项里写明，不得当成通过或当成"无问题"。
2. **根因结论须有支撑**：只有日志消息形态（"最后一条/最响的一条消息"）不构成根因；根因结论必须至少有其一波形导出（`dbg wave`/`dbg extract`）、`fx`/`fx tol` 复算、参考模型同激励重算支撑，并落到 `file:line` 或可复算数据。
3. **小结必含缺失证据与置信度**：调试事项与本轮小结必须写明——还缺哪些证据（如"无 FSDB，未做波形对点""seed 只跑了 1 个"）、结论置信度（高/中/低）与补证途径；拿不准就写"暂定"，不写"确认"。

只有拿不到 FSDB（如只能跑 VCD）时才退回 TB 临时探针：层次引用只读 DUT 信号，按节点 valid 门控 `$fopen/$fdisplay` 落盘；探针用 `//DBG_BEGIN … //DBG_END` 包住，送审前从源码删除，并归入交付自检"调试打印已清除"。

## 失败分诊树

```text
RESULT FAIL / 首条 TB_ERROR / 断言失败 / 超时挂死 / 覆盖率洞
  → ① 日志：RESULT、[SCOREBOARD SUMMARY]、[CASE_END]、首条 TB_ERROR、期望/实际、seed
  → ② case record：cases/<case_id>.json（test/seed/config/约束 ID/五元组/首错）
  → ③ case replay：同 seed/配置复现；不复现 → 归 tb（race/环境问题）
  → ④ 波形/查询：dbg signals → dbg wave / dbg extract / dbg npi trace
  → ⑤ 对照说明书：CHECK-ID 的规格章节、期望来源、容差、常见误报
  → ⑥ 归属八类（下表）→ ⑦ 开调试事项（item --side <归属>）→ L0–L3 回修 → 重跑 → 更新地图/覆盖 bin
```

| 归属 | 典型证据 | 改哪 | 边界 |
|------|----------|------|------|
| `rtl` | 期望与规格一致，实际与期望不符；RTL 变量/状态错 | 不改 DUT（不在本框架内），走 V2D 缺陷复现包 `feedback/<F-id>/` 给开发侧 | 验证侧只提供 case record + replay + 波形 |
| `refm` | golden/C 模型与 DUT 差、refm 同激励复算与黄金向量不符 | `testbench/{dut}/comp/` 的 refm、`model/`、`env_doc/{dut}_refm_spec.md` | 先确认 refm 独立（不复刻 RTL） |
| `env` | vif/config_db 下发错、agent 连接错、phase/objection、复位/超时、RAL 镜像错 | `testbench/{dut}/` 的 env/agent/cfg/ral 接线 | 采样点要在 monitor、不在 driver |
| `tb` | sequence 激励时序错、用例期望写错、race/跨 seed 污染、replay 不复现 | `testbench/{dut}/tc/`、`seq/` | 改完重跑自测（V11） |
| `spec` | 规格书自身矛盾/缺关键参数、节拍或复位语义没写清 | 上游交付包（走 V2D 反馈），验证侧回填 env_arch/agent_spec 的引用 | 不在验证实例内改开发文档 |
| `constraint` | 随机分布够不到边界、非法组合未约束、解空间过紧/矛盾 | `testbench/{dut}/rand/` 与 `vplan_doc/{sys}_rand_spec.md` | 改公共约束回 V5（并回 V2 约束清单） 并按指纹级联；取值类改动走裁决 |
| `golden` | 黄金数据过期、生成脚本/输入改过、格式不符 | `testbench/{dut}/data/` 与 `golden` 登记 | 旧数据不得继续当有效期望 |
| `vplan` | 功能点漏了/重复、通过准则落不到 checker、覆盖 bin 与用例对不上 | `vplan_doc/`（V1–V3）与 `cov_doc/` | 范围变化属方向性，走裁决并回退对应停点 |

归属判断只认证据：能复算的差异、能指到 `file:line` 的实现、能对上的规格章节；"感觉像 RTL 问题"不算归属。

## 调试事项与回修升级

1. **定位**：按前半段拿到用例名、seed、首条 `TB_ERROR`、最小复现命令与归属。
2. **证据**：把"哪一级的哪个量、在哪个点上与参考不一致"落到可复算的数据上——`dbg extract` 导出、`fx` 复算、参考模型同激励重算、golden 对点。没落到数据上的结论不算证据，不许据此改代码。证据条目按 `{kind, path, span, hash}` 落进事项（见"证据结构化约定"），文件型证据带行区间。
3. **登记**：开工先 `item <sys> open --kind 调试 --side <rtl|refm|env|tb|spec|constraint|golden|vplan> --text "<事项一句话>"`；排查进展与修法用 `item set --id <M号> --text "<当前做法>"` 覆盖（不写根因、改法步骤与 seed），证据用 `--evidence` 挂上。
4. **定修法**：按改了什么口径定级（L0–L3）。**L0/L1 由智能体按证据自行决定**，不打断开发者，定级与结果进简报；**L2/L3 是决策**（打断）：组件结构、接口、oracle 形态、覆盖目标或验证范围要变时，登记待裁决，开发者点选后才改。
5. **迭代验证**：改一轮跑一轮，直到失败现象消失，且**不是**靠放宽期望、改软容差、删用例、屏蔽断言换来的通过。
6. **回修**：确认收敛后按下表回修文档并重跑受影响停点；在途事项闭合前，`blocked_by_items: true` 的停点不得送审。

| 级别 | 改了什么 | 回修动作 |
|------|----------|----------|
| L0 | 只改实现写法；组件功能、接口、驱动/采样时序、refm 算法、容差、复位与配置口径都不变 | **不回修**。规格写行为与口径，不描述代码怎么写 |
| L1 | 组件功能或 refm 算法/期望口径变了、断言或覆盖语义变了、约束语义变了（拍数、容差、分布、采样窗口随之变） | 回修受影响的 `agent_spec`/`refm_spec`/`scb_spec`/`assert_spec`/`rand_spec` 与 `env_arch` 通过准则章；`advance <sys> --stop <承载该章的最早停点> --to 进行中` 退回重推（重新推进由 `tick` 做） |
| L2 | 接口/vif、事务字段、env/agent 组成、config_db 路径、RAL 地址映射或时钟复位结构变了 | 回修 `env_arch` 接口与连接章、`agent_spec`、`ral_spec`，退回到承载该章的最早停点（接口/连接退 V2/V4）并级联；收尾把结构变化入库为裁决（`item end --id <M号> --level L2 --sync "<回修章>" --decision <D号>`） |
| L3 | 触及验证范围、环境架构取舍、oracle 形态（refm_mode）、覆盖率目标或 GLS 策略 | 先入库裁决（`item end --id <M号> --level L3 --sync "<回修章>" --decision <D号>`），再按裁决回修 vplan/env_arch/refm_contract/cov_plan/gls_plan；退回停点按裁决自己的 `--stop` 与依赖闭包级联 |

- 定级只看"改了什么口径"，不看改了几行：删掉一整块实现但口径不变仍是 L0，改一行容差仍是 L1。
- 与已入库裁决冲突的修复（例如实测证据表明某条容差或约束裁决写错了）不得静默改代码：先提报该裁决的修订或撤回，按裁决结论回修。
- 回修会改指纹：`status` 按指纹把对应停点判过期，先 `advance <sys> --stop N --to 进行中` 退回，其后已启动的行自动级联退回；退回与级联由主持者在收尾之前做完，`item end` 不代为 `advance`。
- 回修只改受影响章节，横向同步同链的其他规格文档，不让同一个量出现两个数值。

## 用例记录与 replay

失败必须能从"再跑很多 seed 碰运气"变成"一条命令、确定输入、单独复现"：

- 失败时记录 `cases/<case_id>.json`：`case_id/run_id/test/seed/regression/versions{rtl,tb,refm,model,golden,uvm,tool}/config/constraint_ids/stimulus_digest/first_error/wave/repro_cmd`。
- 同时生成 `cases/<case_id>_repro.sv` 与输入快照 `.mem`（生成物，请勿手改；生成器与命令登记在调试地图"变更记录"）。
- replay 判据：同 seed/配置重跑必须复现**同一条首错**；不复现则升级为 tb race/环境问题，不得直接归 rtl。
- 复现命令的生成走 `replay-gen <sys> --repro-cmd <case_id|R号>`：从 `cases/<case_id>.json` 或 R 号运行记录生成一条**不执行**的复现命令字符串（单用例单 seed 口径），直接贴进调试事项；它只读台账，不跑仿真、不写文件——真正的运行仍只经 `framework.py run` 入账。
- 修好后的 replay 进回归清单防回归，但默认不进覆盖率与门级门槛（`gate: false`）。
- 排查过程中在事项上留证据：`item set --evidence <cases/... 或 R号> [--evidence-span <起>-<止>]`；`item end` 闭合时证据（含 `{kind, path, span, hash}` 结构化条目）进事件日志。

## 结论写回文档

- 调试失败的归属、证据、修法写进事项（`item`）与本轮小结（`summary`），不在产物里贴大段日志或波形截图。
- 结论涉及接口、容差、约束或覆盖口径的：同步回填对应产物章节；需要开发者点选的方向/数值停下提报，不自行决定。
- 平台代码改动后必须同步 `debug_doc/{sys}_tb_debug_map.md`（组件说明书、CHECK-ID 行、变更记录）；`debugmap` 闸门按"代码锚点变了但地图没更新"阻断。
- 覆盖率洞按 `rules/cov.md` 归因（不可达/约束过紧/缺用例/TB 缺陷/规格歧义），不回填成"已覆盖"。

## 常见错误

- 不看日志直接开波形，最后发现是参考模型写反了符号
- 只报"仿真不过"，不给用例名、seed、首条 `TB_ERROR` 与 R 号
- 把 `RESULT : FAIL` 当成工具退出码问题去查
- 只看一个 seed 就下结论；或把"偶发"当结论
- 结论只留在对话里，既没开调试事项也没写小结
- 改完平台代码不回修调试地图，或回修了地图没重跑 V11 自测
- 用放宽期望、改软容差、删用例、屏蔽断言换通过
- 把空结果（无 TB_ERROR、0 用例、无覆盖数据）当成通过
- 根因只有日志印象，没有波形导出/`fx` 复算/参考模型重算之一支撑
- 小结不写缺失证据与置信度，把"暂定"写成"确认"
- replay 没复现同一条首错就直接归 rtl

## 交付前自检

1. 每条失败都有复现命令（场景/用例/seed）与 R 号，证据挂在事项上；文件型证据带行区间与 sha256
2. 归属八类之一，且有 `file:line` 或可复算数据支撑；根因有波形/复算/参考模型重算之一支撑
3. 小结写明了缺失证据与置信度；没有把空结果当通过
4. 调试事项已按级别收尾（`item end`）；L1 以上文档已同步，L2/L3 已入库裁决
5. 平台代码改动已同步调试地图，V11 自测已按指纹重跑
6. 在途调试事项已全部闭合；未把大段日志或波形截图贴进产物
