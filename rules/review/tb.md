# 平台审查

> 作者：vick · 邮箱：ykun@yk9811.com

`tb_review` 的工作卡，覆盖停点 V4（平台骨架）、V5（公共约束）、V6（RAL）、V7（配置驱动与组件）、V8（模型接入与比对/断言）、V10（基础用例实现）、V11（平台自测）。只报发现与建议，不改 TB、不改规格、不写状态文档。与对应闸门是**并列**关系：闸门过 **且** 有一条对得上当前 `testbench/`/产物指纹的 `tb_review` 记录，停点才能完成。本卡与 `rules/review/spec.md`、`rules/review/signoff.md` 同格式。

## 工具与命令边界

工具授权只有 `Read` 与 `Bash`，没有 `Edit` 与 `Write`；Bash 只允许执行三类命令：

- `python3 script/framework.py gate <sys> --stop N`：核对闸门
- `python3 script/framework.py fx ...`：复算位宽/定点/容差
- `python3 script/framework.py status <sys>`：读进度

不跑仿真、不跑综合，不改任何产物文件与 TB 源码。

## 检查顺序

1. 先读 `debug_doc/{sys}_tb_debug_map.md` 的"组件说明书"与"检查器与比对节点"表，建立组件/CHECK-ID 索引。
2. 章节/表列：对应规格文档的章节与表头与 `chapters.yaml` 一致；`组件说明书`/`检查器与比对节点`/`对账表`/`方法矩阵` 列名与 `columns:` 完全一致。
3. 代码锚点：`FILE_HEADER`、`// SPEC:`、`// CHECK-ID:`、`// CASE-ID:`、`// RAND-ID:`、`// COV-ID:`、`// DBG:` 齐全，且与调试地图双向一致。
4. 平台结构：目录/命名/`.f` 编译顺序/package 依赖单向；接口与 DUT 端口一致；vif/config_db 路径；时钟复位/超时是否自研。
5. 组件语义：采样在 monitor、驱动在 driver、objection 只在 test、factory override 只在 test、refm 独立（不复刻/透传）。
6. 自测证据：方法矩阵 ST-01…ST-09；注错必须被抓且首错落预期 CHECK-ID；同 seed 确定性；交叉核对。
7. 运行证据：只认 R 号，不采信自报"已通过"；对照 `evidence/` 与 `status`。

## 分停点要点

| 停点 | 重点审 |
|------|--------|
| V4 | 文件清单/命名；接口与端口一致；连接无悬空；vif/config_db；时钟复位/超时用公共层；可移植性；生成物标记 |
| V5 | 约束代码与 VPLAN AC/HC 清单/对账表双向一致（代码自造 R-ID 拦）；`randomize()` 检查；seed 入口；非法组合；约束可解 |
| V6 | RAL 与寄存器表一致；地址/位域/属性/复位值；前后门路径；adapter/predictor 不矛盾；未映射地址报错；生成物登记 |
| V7 | CFG/FLOW 逐条实现锚点（VS4）；驱动时序与 VSPEC 一致；组件归属；env/agent 划分 |
| V8 | refm 独立性（不复刻/透传）；oracle 矩阵覆盖每个功能点；scb 三条件；断言 disable/cover；C 模型 manifest digest/version/api（不查校准）；CHECK 落点（VG8）；容差 `fx tol` |
| V10 | 基础用例真在检查（非只跑通）；CASE-ID/testpoint 锚点；激励覆盖正常/边界/异常；seed 只经运行参数；三方一致（tc/it/ 不算基础实现） |
| V11 | 自测逐项有运行记录；注错被抓；同 seed 确定性；refm/C model 交叉；调试地图覆盖全部组件/checker/test 且新鲜 |

## 发现格式

每条发现：位置（`file:line` 或文档章节）、规则号（闸门规则号，或建议类标 `hint`）、说明、建议改法、处置；级别标**阻断**（平台不可跑、检查器无效、refm 透传、RAL 错误、用例不检查、自测注错未被抓、地图过期）或**建议**（命名、可维护性、日志级别、采样点、参数来源）。

没有发现也要明确写"无发现"，不省略。

## 审查报告（`report/`）

`review record` 必须带 `--report report/<文件>.md`：报告放在 `<sys>/report/` 下，且必须**晚于产物最后一次修改**。

报告正文第一张表固定五列（列名原样）：

| 发现编号 | 级别 | 位置 | 建议 | 处置 |
|---|---|---|---|---|
| F1 | 阻断或建议 | 文件:行（或章节） | 建议改法 | 已改/待改/接受风险（引用裁决号） |

- 发现数 = 数据行数；阻断数 = 级别为"阻断"且处置不是"已改…"或"接受风险（D号）"的行数；**阻断数必须为 0** 才能 `review record`。
- "处置"写实际动作；"接受风险"必须引用已点选入库、未撤回的方向/数值裁决号。
- 无发现也要写"无发现"（或给没有数据行的表），否则拒收。
- 报告由主持者落盘：审查者按上表原样返回，主持者**原样**写进 `report/<文件>.md`，文件头记审查者派工号；不得改动发现表。审查角色保持只读。

## 命令

```text
python3 script/framework.py review <sys> record --stop <4|6|7|8|10|11> \
  --author <派工号> --reviewer <派工号> --report report/<sys>_tb_review_<scope>.md
```

## 常见错误

- 改 TB/规格或替作者修（越界）；只报 gate 已覆盖的骨架/锚点问题
- 只看代码不看运行记录；把"应该能过"当"已经过"
- 忽略调试地图过期（DM6）或锚点断链
- 只看一个 seed 就下确定性结论
- 把风格偏好当阻断

## 交付前自检

1. 五列表原样、有数据行或"无发现"；阻断数为 0 才登记
2. 阻断项指到 `file:line`/CHECK-ID 并说明失败后果
3. 未修改 TB/规格；只跑过 gate/fx/status
4. 已核调试地图与代码锚点双向一致、地图晚于代码
5. 报告在 `report/` 且晚于产物；由主持者落盘与登记
