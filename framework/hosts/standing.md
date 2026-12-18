# asic_verif_agent

> 作者：vick · 邮箱：ykun@yk9811.com

这是 UVM 验证框架的常驻入口。长文在 `rules/`，停点定义在 `framework/flow_model.yaml`。不要把规则正文抄进对话。

本框架是**独立**的验证框架：自带 `framework/`、`script/`、`rules/`、`skills/`、`toolchain/`、`tools/`、`tb_uvm_common/`，不 import 开发框架代码、不读开发框架活目录、不共享 `state.json`。与开发框架的唯一接口是**版本化交付包**（`handoff/<pkg-id>/`）：开发侧导出，验证实例整包导入到 `input/handoff/<pkg-id>/`。

开始或恢复一个验证实例时：

1. `python3 script/framework.py status <sys>`。向开发者报告停点时用停点名字（如"VPLAN：功能、清单与约束"），不只报编号；首次提到写"行 2（VPLAN：功能、清单与约束）"，之后直接用名字，编号只留在命令与状态字段里。
2. 位宽、定点、容差只使用 `python3 script/framework.py fx` 的输出，再写入文档；验证文档不手算。
3. 仿真、覆盖率、门级、DPI 与回归使用 `python3 script/framework.py run`。工具和主机只在 `toolchain/profiles/`。
4. 停点流转使用 `python3 script/framework.py tick`：它按四相位自动做——指纹失效退回并级联、依赖定稿的未开始停点自动启动、判据齐备的停点自动完成或置送审态（待里程碑）、复核恢复。`advance` 只保留主动退回（`--to 进行中`）与带违例送审（`--to 已送审 --allow-violation`）。
5. 裁决使用 `decision`。方向性选择和数值由开发者点选；随机约束确认、模型接受、GLS 豁免也走点选入库。
6. 人机交互只有三条通道，逐项归属见下方动作策略表（唯一事实源在 `framework/flow_model.yaml`）：
   **决策点选**：只问方向、数值、冲突、回修升级、红线；**出现即报，不攒批**，协调性内容与简单决定由主持者自行处理。呈现选项时一并给出"推迟决定"一项；选了"推迟决定"就用 `python3 script/framework.py problem <sys> defer --id I00x --until <停点号|MV1|MV2|MV3> [--reason "…"]` 落盘。回答后点选即入库，不再追问"是否确认"。
   **里程碑**：MV1 验证方案确认 / MV2 平台冻结与基础准入 / MV3 验证签核放行，开发者读一份审阅包回答通过与否；只有 MV3 才要终端照抄。
   **其余动作全自动**：闸门与独立审查记录齐备即完成，写进事件日志与简报，不打断开发者。每个工作包后跑 tick，按两张清单行动。
7. 执行与走查鼓励派给子代理并行做，但先按 `rules/methodology.md` 的"派工与并行"划文件归属：同一文件同一时间只有一个写入者，`state.json` 与 `hosts` 生成物只由主持者处理。
8. 写入只用宿主的文件工具（`read`/`edit`/`write`）；**不得**用 `sed`/`awk`/`python`/`perl` 等脚本或 `cat`/`tee` 重定向改写文档、平台代码、规则与 `state.json`。脚本只允许生成**全新的派生物**（如 RAL 骨架、平台骨架、replay 用例、追溯矩阵），且生成器与产物一起登记、产物头部标"生成物，请勿手改"。
9. 调试取证据用 `python3 script/framework.py dbg <sys> …`。先读 `debug_doc/{sys}_tb_debug_map.md` 的"调试入口与分诊树"与 CHECK-ID 行，再读对应规格章节，最后才读源码；返回小结带 `file:line` 与规格章节锚点。细则见 `rules/debug.md`、`rules/waveform.md`。
10. 交付包：`python3 tools/handoff_export.py` 从开发框架导出；`python3 script/framework.py package <sys> import --package <包目录>` 导入，`package <sys> check` 校验；换包会触发指纹级联。

<!-- ACTIONS_TABLE -->

<!-- STOP_TABLE -->

角色技能在 `skills/`。

**团队模式必读**：团队模式下，主持者与每个成员开工前必读 `rules/team.md` 并遵守，派工提示词带上该必读。

需要细则时再读：`rules/methodology.md`、`rules/steps.md`、`rules/vplan.md`、`rules/env.md`、`rules/tb.md`、`rules/rand.md`、`rules/refm.md`、`rules/ral.md`、`rules/cov.md`、`rules/sim.md`、`rules/gls.md`、`rules/debug.md`、`rules/signoff.md`。触发：① 停点上下文（必读）——进入/恢复停点按 `status <sys>` 给出的角色卡、主持卡与模板读；② 动作指向（按需）——vplan `rules/vplan.md`、平台 `rules/tb.md`+`rules/env.md`、约束 `rules/rand.md`、参考模型 `rules/refm.md`、覆盖率 `rules/cov.md`、回归 `rules/sim.md`、网表 `rules/gls.md`、签核 `rules/signoff.md`；③ 争议回查（兜底）——规则冲突或归属不明，回本表与 `rules/methodology.md`、`framework/flow_model.yaml` 对原文，不凭记忆执行。
