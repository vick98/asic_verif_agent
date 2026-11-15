# 闸门与规则号

> 作者：vick · 邮箱：ykun@yk9811.com

闸门名 → 检查函数见 `framework/gates/run.py` 的 `GATES` 注册表；`flow_model.yaml`
里出现未注册的闸门名时 `gate`/`tick` 直接报错（fail-closed），不允许静默空转。

| 闸门 | 规则号组（在用） | 主要停点 |
|------|------------------|----------|
| `handoff` | HD0–HD7 | V1、V12、V15 |
| `docs` | S1/S2/S3/S6/S7/S8、P1/P2/P4/P5/P6、U1、K1 | 所有文档停点 |
| `vplan` | VP0–VP5、VC0–VC4、VC6、VC7、TR2 | V1、V3 |
| `trace` | TR2（矩阵存在、表非空、功能点的用例列非空；解析复用 vplan） | V3 |
| `vspec` | VA0–VA5 | V2 |
| `tbstruct` | VG0、VGF、C0、C1 | V4 |
| `rand` | VR0–VR7 | V5、V6 |
| `refm` | VG0–VG7 | V7 |
| `golden` | golden | V7 |
| `ral` | RAL0–RAL6 | V8 |
| `covplan` | CP0–CP4 | V9 |
| `tc` | T0–T2、T6、TC1、TC4、TC5 | V10 |
| `selftest` | ST1–ST5 | V11 |
| `debugmap` | DM1–DM6 | V11 |
| `smoke` | SM1–SM3 | V12 |
| `sim` | REG3、SM1（按场景） | V12、V13 |
| `regress` | REG0–REG5 | V13 |
| `coverage` | CC0–CC4、COV | V14 |
| `gatelevel` | GLS0–GLS3、GLS5、GLS6 | V15 |
| `signoff` | SIGN1–SIGN7 | V16 |

保留号（当前实现未用；留给对应语义扩展，其他闸门不得挪用）：
`VP2`、`VC5`、`T3–T5`、`TC2`、`TC3`、`ST6`、`SM4`、`REG2`、`REG5`、`CC3`、
`GLS4`、`SIGN0`。

关键语义（与实现同步，改代码必须同步本文）：

- `level=hint` 只提示不阻断。**缺运行记录类发现一律阻断**（SM1/ST2/REG3/GLS2 的
  “缺 … 运行记录”）：手写报告不能替代一次真实运行；“输入已变更需重跑”类提示保持 hint。
- 轻运行档（`run sim --stage compile|elaborate|list`）同样记 R 号，但**不作全量口径
  证据**：`engine/runs.is_full_stage` 是唯一口径助手，`sim`/`smoke`/`selftest`/`regress`
  闸门的"最近运行"选择器与 `latest_full_regression` 都按它过滤。
- `VP5` 规格引用一致性：vplan/追溯矩阵引用的端口/寄存器名须存在于交付包 extracts
  （引用不存在或部分引用漏引→阻断；零引用→hint）；生成物头部行（"生成物，请勿手改"
  标记与重生成命令）不参与扫描。`VC6` 高风险功能点（vplan 功能点
  清单"风险"列=`高`）须有"压力/长随机"视角用例行。`VC7` 交付包寄存器表非空时
  用例计划须有 CSR 标准族用例行（场景/类型含 csr + 行内含 uvm_tb_csr_*_seq 类名；
  空表/无包不判）。`S8` 必填章节非占位（TODO/TBD/
  待补/待填或表头无数据行）。`C1` 已识别辅助事件端口须在 sim_top 例化连线并下发 vif。
  `RAL6` RAL 重生成 diff 为空（旧产物无重生成命令时跳过不报）。
- 交付包（`handoff`）：
  `HD2` 对 MANIFEST 每个 item 核 sha256，**item 缺 sha256 字段同样是违例**（不再跳过）；
  `HD5` 按 realpath 断言包内——`package` 字段必须落在 `input/` 之下，item 路径拒绝
  绝对路径、起始 `..` 与中段 `..`，包内软链一律拒绝；
  `HD6` 仍是包级别与停点匹配；
  `HD7` 在包内带 `CHECKSUMS.sha256` 时逐行按 `digest␣␣path` 重算 sha256，不一致或
  缺文件记违例。
- 裁决号引用：正文里必须出现**完整且有效**的 `D<阶段>-NNN` 才算引用——有效 =
  已入库、未撤回（refm `VG2`、covplan `CP3` 口径；正文含 “DUT” 这类字母 D 不算）；
  GLS 失败豁免（gatelevel `GLS3`、signoff `SIGN5`）额外要求裁决为**方向/数值类**，
  与动作表 `gls_exemption` 的 `decision_id` 前提同口径；“裁决须指向本次违例”的
  完整语义尚未实现（代码内 TODO）。
- 追溯矩阵：`trace` 闸门与 vplan/signoff 复核同一份矩阵；路径优先取停点 `inputs:`
  字段声明的路径，表头按 `chapters.yaml` 的 `columns: 追溯矩阵` 列识别。
- 覆盖率阈值：闸门与运行层（`profile_run.judge`）同口径——剖面 `coverage_defaults`
  参与基准，`testbench/cov_gate.txt` 只能上调；下调项要有规则号 `COV` 且豁免引用
  存在且未撤回的裁决。

豁免口径：豁免按 (rule, where) 精确匹配 finding，且引用的裁决必须存在且未撤回、
方向/数值类；指纹（fingerprint）与“未登记/未校准”类发现不可豁免。
