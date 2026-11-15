# 文档

> 作者：vick · 邮箱：ykun@yk9811.com

验证实例的文档分三类，用途和写法都不同：

- **控制文档**：`*_status.md` 与 `*_decision.md`。只记进度、问题与裁决，不写验证内容。
- **产物**：`input/`、`vplan_doc/`、`env_doc/`、`cov_doc/`、`debug_doc/`、`regress_doc/`、`evidence/`、`signoff/` 下的文档，只写验证本身。`evidence/` 放受闸门的运行证据报告（自测/冒烟/回归/覆盖率/GLS），和审查报告分开：审查报告属工作底稿。产物受章节模型约束，docs 闸门 `S8` 检查必填章节存在且非占位（正文 TODO/TBD/待补/待填或表头无数据行）——计划写了壳没写肉不能送审。
- **工作底稿**：审查报告、转上游的反馈单、处置记录。放 `report/`，只记发现与处置过程，不进闸门、不具效力。

控制文档随验证实例走，由引擎与主持者维护；产物由角色按章节模型写；工作底稿由主持者与审查角色写。三类不要混：产物里不写进度，控制文档里不写验证正文，底稿里的发现处置完就进裁决表与问题清单，不留在底稿里当在办项。

## 产物目录与命名

| 内容 | 路径 |
|------|------|
| 交付包导入声明（机器源） | `input/{sys}_handoff.yaml` |
| 输入总览（人读） | `input/{sys}_input.md` |
| 交付包副本（只读） | `input/handoff/<pkg-id>/`（`MANIFEST.yaml`、`CHECKSUMS.sha256`、`docs/`、`extracts/`、`rtl/`、`netlist/`、`golden/`、`model/`） |
| 验证计划 | `vplan_doc/{sys}_vplan.md` |
| 用例规划 | `vplan_doc/{sys}_case_plan.md` |
| 追溯矩阵 | `vplan_doc/{sys}_trace_matrix.md`（生成物） |
| 随机约束输入/说明 | `vplan_doc/{sys}_rand_input.md`、`vplan_doc/{sys}_rand_spec.md` |
| 环境架构 | `env_doc/{sys}_env_arch.md` |
| agent / refm / scb / 断言 / 契约 | `env_doc/{dut}_agent_spec.md`、`{dut}_refm_spec.md`、`{dut}_scb_spec.md`、`{sys}_assert_spec.md`、`{sys}_refm_contract.md` |
| RAL 规格 | `env_doc/{sys}_ral_spec.md` |
| 覆盖率计划与机器源 | `cov_doc/{sys}_cov_plan.md`、`cov_doc/cov_map.yaml` |
| 平台代码说明书/调试地图 | `debug_doc/{sys}_tb_debug_map.md` |
| 回归 / GLS 计划 | `regress_doc/{sys}_regress_plan.md`、`regress_doc/{sys}_gls_plan.md` |
| 运行证据报告 | `evidence/{sys}_tb_selftest.md`、`{sys}_smoke_report.md`、`{sys}_regress_report.md`、`{sys}_cov_report.md`、`{sys}_gls_report.md` |
| 验证签核 | `signoff/{sys}_verif_signoff.md`（引擎渲染，不手改） |
| 平台代码 | `testbench/{dut}/`（`{dut}_if.sv`、`{dut}_tb_pkg.sv`、`{dut}_sim_top.sv`、`{dut}_tb.f`、`comp/`、`rand/`、`tc/`、`cov/`、`seq/`、`stub/`、`data/`） |
| 寄存器模型 | `regmodel/{sys}_ral_pkg.sv`（生成物） |
| C 模型与 manifest | `model/<algo>/`、`model/model_manifest.json` |
| 用例记录与 replay | `cases/<case_id>.json`、`cases/<case_id>_repro.sv` |
| 里程碑结论摘要 | `milestone_notes/MV1.md`、`MV2.md`、`MV3.md` |
| 审查报告（工作底稿） | `report/<sys>_<scope>_review.md` |
| 控制/裁决/事件/备份 | `<sys>/state.json`（只由主持者按命令写）、`events.jsonl`、`.state_backups/` |
| 运行工作区 | `work/`（编译、日志、覆盖率库、jobs、dbg 产物；工具产物，不手工改写） |

`{sys}` 为验证实例名，`{dut}` 为被测模块/顶层名；`scope: sys|module` 与 `dut:` 在 `input/{sys}_handoff.yaml` 声明。一个验证实例只对声明范围内的 DUT 负责，vplan、覆盖率与签核不外推到其他实例。

## 产物的通用写法

- 正文从第 2 节起；标题与正文之间不插入进度表，简介不超过一句。
- 章节名与顺序**必须**来自 `framework/templates/chapters.yaml` 的 `documents:`（按目录与文件名 `match` 选条目）；不得自造章节。章节名只写名字，编号用 `## 2 名称` 形式。
- 表头列名与顺序**必须**来自 `chapters.yaml` 的 `columns:`（`功能点清单`、`用例规划`、`组件说明书`、`检查器与比对节点`、`对账表`、`方法矩阵`、`追溯矩阵`、`输入清单`、`端口表`、`寄存器表`）；其余表按模板正文写作。
- 正文不写"待裁决""自审""下一步"这类过程话；过程写进小结或控制文档。
- 依裁决改过的地方用 `〔D<阶段>-NNN〕` 标记（点选入库即领正式号，没有临时号要替换），例如 `〔D2-001〕`。
- 定义处写全（位宽、格式、容差、来源一次写清）；引用处写一句结论，并指向本实例的章节或交付包章节。
- 数值、位宽、地址容量只粘贴 `python3 script/framework.py fx` 的输出；容差只粘贴 `fx tol` 的 `GOLDEN_TOL`；验证文档不手算。
- 运行结论只引用运行记录号（R 号），不抄工具日志；覆盖率数字只引用合并记录。
- "待确认"标注必须带一个仍打开的问题号（形如 `〔I003〕`）；问题关闭后同步删标注或改成裁决号。
- 前向占位（如"agent 数量行 2 定"）在后续停点定名之后仍然为真：名字由规格书与裁决承载，不回填；但后续裁决改掉已完成产物里已写死的数值或结构时，必须回填并按指纹级联退回重推。

## 控制文档

### `*_status.md`

由引擎渲染。一章一节，写当前位置、流程状态、产出物台账、待解决问题、在途调试事项、恢复入口与小结。进度只看状态枚举，不写"差不多完成"这类模糊说法；台账里的产物路径要真实存在。

### `*_decision.md`

由引擎渲染。写已入库裁决与待裁决问题。每条裁决含编号（`D<阶段>-<三位流水号>`）、类别（方向/数值/记录）、正文、来源（点选来自哪个问题与哪个选项，或 `mark:文件:行`）与入库时间；待裁决问题一节列未关闭的取舍问题与候选，点选后自动关闭。撤回的裁决保留在原编号下并标"已撤回"，不重新入库。

类别由提交者自报。方向与数值必须来自开发者点选并级联；记录类由智能体入库、不级联，疑似夹带实质变更的条目在里程碑审阅包里高亮。数值类裁决正文只粘贴 `fx`/`fx tol` 输出，不写手算数字。

## 工作底稿与审查报告（`report/`）

审查报告、转上游的反馈单、处置记录属工作底稿：放 `report/`，不进闸门，**不具效力**——效力只在裁决、交付包强约束、权威、参考这四级里，底稿不在其中。

- 报告只报发现与建议，不改产物；发现同时用 `problem <sys> add --kind 阻断|待裁决 --stop N --text "..."` 登记到问题清单，在办状态以问题清单为准。
- 发现处置完毕、对应停点重新送完成后，报告即**归档**：不再作为在办清单，不再在恢复入口、小结与产物里被当作依据引用；此后追踪以 `decision <sys> list` 与 `problem <sys> list` 为准。
- 产物正文只引裁决号与章节，不引报告编号；报告编号只留在问题条目的 `source` 里作来源留痕。
- 归档用 `review <sys> archive --stop N --report report/<文件>.md [--reason "处置结论"]` 生成 `报告路径.archive.json` sidecar，记录归档时间、处置结论、完成指纹与在办依据；报告正文与摘要保持不变，不追改，sidecar 不替代原始证据。
- 审查报告的固定格式、五列表与计数口径见 `rules/review/spec.md`、`rules/review/tb.md`、`rules/review/signoff.md`；报告必须晚于被审产物及其全部输入、当前交付包的最后一次修改。登记后报告不可覆盖或删除，完成与里程碑确认会重查报告摘要及阻断数；同一产物指纹与报告摘要重复登记会被拒绝。

## 生成物

以下文件由脚本/引擎生成，头部标「生成物，请勿手改」，并写重生成命令：

| 生成物 | 生成器 | 备注 |
|--------|--------|------|
| `regmodel/{sys}_ral_pkg.sv` | RAL 生成器 | 寄存器表唯一源；改表后重生成 |
| `testbench/{dut}/` 骨架 | UVM 骨架生成器（`tb-gen`） | 生成后由角色填写，骨架标记清零 |
| `vplan_doc/{sys}_trace_matrix.md` | 追溯矩阵生成器 | 人工只改 `vplan_doc/` 与 `case_plan.md` 的源表 |
| `cases/<case_id>_repro.sv` | 用例记录/replay 生成器 | 由失败快照生成，回放用例默认不进覆盖率/门级门槛 |
| `signoff/{sys}_verif_signoff.md` | 签核渲染器 | 不手改 |
| `*_status.md`、`*_decision.md`、`events.jsonl` | 引擎 | 不手改 |

## 常见错误

- 产物标题下面挂一张进度表，或者正文里写"下一步做什么"
- 章节名/顺序与 `chapters.yaml` 不一致，或表头列名自己加一列
- 用未入库的编号直接写进产物（应先入库换成 `D` 号）
- 同一容差/位宽在产物与运行记录里各写一套，还不标出处
- 引用开发文档时只写"见交付包"，不写包 id、路径与章节
- 把验证正文写进 `*_status.md`，或把审查报告放进 `evidence/`
- 手改生成物（RAL、trace matrix、签核记录），产物与生成源从此分叉

## 交付前自检

1. 产物正文从第 2 节起，没有进度表与过程话
2. 章节名与顺序逐个对得上 `chapters.yaml`；登记表的列名与顺序对得上 `columns:`
3. 依裁决改过的地方都带 `〔D…〕`；"待确认"标注带仍打开的问题号
4. 定义处写全，引用处有结论且指向章节；数值/容差来自 `fx`/`fx tol`
5. 控制文档、产物、底稿各归其位；`evidence/` 与 `report/` 不混
6. 生成物有「生成物，请勿手改」与重生成命令，且没有被手改
