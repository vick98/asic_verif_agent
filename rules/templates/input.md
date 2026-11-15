# 输入总览模板

> 作者：vick · 邮箱：ykun@yk9811.com

对应章节模型的 `input`（停点 V1）。产物：`input/{sys}_input.md`，人读摘要；机器源是同目录的 `{sys}_handoff.yaml` 与 `handoff/<pkg-id>/MANIFEST.yaml`。正文从第 2 章起，章节名与顺序以 `framework/templates/chapters.yaml` 的 `input` 条目为准。本文只写"从交付包读到了什么、可不可信、对验证意味着什么"，不复述开发文档正文。

## 2 输入清单

表头列固定为 `类型 | 包内路径 | 摘要 | 说明`（与 `chapters.yaml` 的 `columns:` 一致）。

| 类型 | 包内路径 | 摘要 | 说明 |
|------|----------|------|------|
| info | docs/info_input/<sys>_info_overview.md | 输入要点 A001–A014；可信度分级；红线五问答复 | 强约束 6 条 |
| flow | docs/flow_doc/<sys>_flow.md | 节点表 9 行、定点格式、边界与舍入 | 行 2 处理流程依据 |
| plan | docs/plan_doc/<sys>_plan.md | 模块划分 4 个、类型 leaf/group、前后级 | 决定平台 scope |
| spec | docs/spec_doc/<sys>_spec.md | 端口 18 个、寄存器 8 个、实例化契约 | 行 2/8 核对源 |
| module_spec | docs/spec_doc/<dut>_spec.md | 逻辑块 6 个、测试要点 12 条 | 功能点/用例来源 |
| extract | extracts/ports.json | 端口 18 个（名/向/宽/时钟域） | 机械核对真值 |
| extract | extracts/registers.json | 寄存器 8 个（地址/位域/属性/复位值） | RAL 生成输入 |
| extract | extracts/testpoints.json | 测试要点 12 条 | 用例规划输入 |
| extract | extracts/trace_anchors.json | A 编号→节点/模块/测试要点 | 追溯锚点 |

写作要点：类型用固定枚举（info/flow/plan/spec/module_spec/extract/rtl/netlist/golden/model）；包内路径相对 `input/handoff/<pkg-id>/`；摘要每条 1–2 句，只压缩不新增；说明只记疑点、缺口与用途。

## 3 可信度

三档从高到低，判定规则沿用开发侧输入总览（强约束/权威/参考），本文只写本包内各文档的判定与理由。

| 文档 | 档位 | 理由 |
|------|------|------|
| info_input、spec_doc | 强约束 | 强制语义 + 正式文档 + 参数明确 |
| flow_doc、module_spec 逻辑块 | 权威 | 专业可信但部分参数待确认 |
| plan_doc | 权威 | 模块划分与类型明确，选型理由待确认 |
| 旧版文档 | 参考 | 已被新版本取代，指向新编号 |

写作要点：判定必须给一句话理由；角色初判、开发者定级为准；不要把"看起来新"当强约束。

## 4 与开发框架映射

- 交付包 id、`MANIFEST.yaml` 的 `package_id`/`level`/`manifest_sha256`/`produced_at`/`source.framework`/`source.sys`。
- 开发停点产物 → 验证停点输入的对应：info/flow/plan/spec/module_spec → V1；ports/flow → V2；testpoints → V3；registers → V8；rtl → V12/V13；netlist+SDF → V15；golden/model → V7。
- 已知缺口：`known_gaps` 里列出的项（如缺 golden、网表未导出）逐条转成验证侧的待点选项或 defer，不静默跳过。
- 边界：验证侧只读包内文件，不读开发活目录；发现上游问题走 V2D 反馈包。

写作要点：写"包 id + 路径 + 章节"，不复制开发文档正文；引用开发侧裁决/运行记录时给编号。

## 5 验证关注点

- 从输入要点、风险、历史易错点提炼验证关注：算法边界（饱和/截断/溢出）、协议握手/背压、复位与初始状态、配置组合、异常注入、性能/吞吐。
- 每条关注点指向待拆的功能点（V1）或待确认项；不在这里下验证结论。
- 与交付包测试要点的关系：测试要点是"开发侧认为要测的"，验证关注点可以更多，但多出来的要有理由。

示例：

| 关注点 | 依据 | 下一步 |
|--------|------|--------|
| 乘加全精度不溢出 | module_spec §7 + A009 | 拆 VP-<MOD>-003/004，边界用例 |
| 背压时输出保持 | flow_doc §4 节点表 | 拆 VP-<MOD>-007，SVA + 定向用例 |
| 寄存器写 1 清零语义 | registers.json + spec §6 | 拆 VP-<MOD>-011，RAL 前门用例 |

## 6 冲突与未决项

- 跨档冲突：低档让步并写理由；同档强约束冲突不得自行取舍，列双方出处并提报。
- 新旧版本冲突：新版为有效，旧版降为参考并指向新编号。
- 每条待裁决写：涉及编号/位置、类型（冲突/模糊/冗余）、候选处置、建议的"推迟决定"条件。
- 与其他停点的关系：冲突影响功能点或范围时，回 V1 重推；只影响描述口径的按记录类处理。
