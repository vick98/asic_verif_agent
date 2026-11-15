# asic_verif_agent · UVM 验证框架使用说明

> 作者：vick · 邮箱：ykun@yk9811.com

> 写给**第一次接触"智能体（Agent）工作流"**的读者：不需要懂大模型，不需要会写 prompt。
> 如果你只想尽快跑起来，直接看第 5 节；想看命令清单，直接看第 10 节。

## 目录

1. 这个框架是做什么的
2. 九个词看懂它的运行方式
3. 人和智能体怎么分工（最重要的一节）
4. 安装与环境
5. 第一次使用：5 分钟跑一遍
6. 一次完整验证的 16 个停点
7. 智能体每轮输出怎么看
8. 你什么时候会被叫到，怎么回答
9. 三条硬不变量：为什么它糊弄不了你
10. 命令速查
11. 目录结构
12. 常见问题
13. 给维护者：改框架的正确姿势
14. 作者

---

## 1. 这个框架是做什么的

一句话：**它把"一个 RTL 模块从拿到设计资料，到验证签核放行"的全过程，固化成一个可自动推进、可审计的流水线。**

这条流水线由 **16 个停点（工作节点）** 和 **3 个里程碑（人工验收）** 组成：

- 每个停点都有明确的**产物**（要写哪份文档、哪些代码）、明确的**闸门**（机器自动检查合格标准）、明确的**角色**（谁来做）；
- 智能体（AI 助手）按规则一个个停点往下做：写文档、搭 UVM 平台、写约束/参考模型/覆盖率/用例、跑仿真回归、收集覆盖率、做网表仿真、出签核；
- 人只在两类时刻出现：**需要拍板的方向/数值**，以及**三个里程碑验收**；
- 每一步"为什么算做完"都有运行记录、审查记录、指纹和事件日志兜底，事后可以回查。

它**不**做的事情：不产生 RTL、不替代验证工程师的判断、不绑定某一家 EDA 工具。

框架本身由四部分组成：

| 层 | 位置 | 作用 | 打个比方 |
|----|------|------|----------|
| 规则 | `rules/`、`AGENTS.md` | 每个停点写什么、审什么、什么算合格 | 作业指导书 |
| 引擎 | `framework/`、`script/framework.py` | 状态机、闸门检查、证据记录、自动推进 | 流水线控制器 + 质检机 |
| 角色技能 | `skills/` | 每个角色的输入、输出、必读、禁止事项 | 各工位的岗位卡 |
| 工具链 / 公共层 | `toolchain/`、`tb_uvm_common/` | 在哪儿跑什么 EDA 命令；UVM 公共基类 | 车床与标准件 |

还有一整套交付包接口：设计侧（你的 RTL/文档仓库）把设计资料导出成**版本化交付包**（`handoff/<pkg-id>/`），本框架只读导入，不 import 设计侧代码，两者互不污染。

> 想先感受流程？直接跑第 5 节的 5 分钟上手。每个停点交什么，看 `rules/templates/` 里的文档模板与 `skills/` 里的角色卡；16 个停点的进出条件见第 6 节。

---

## 2. 九个词看懂它的运行方式

| 词 | 一句话解释 | 类比 |
|----|------------|------|
| **智能体（Agent）** | 会读文件、会跑命令、会改文件的 AI 助手；它先读 `AGENTS.md` 和 `rules/`，再动手 | 一位新来的验证工程师，读完作业指导书后干活 |
| **主持者** | 主对话里的那个智能体，负责判定、呈现选项、记录裁决、推进状态 | 项目经理 |
| **验证实例** | 一个被测模块（DUT）对应一个目录，如 `mydut/`，里面有 `state.json` 记录进度 | 一个项目文件夹 |
| **停点** | 16 个固定工作节点，每个有产物、闸门、角色、审查要求 | 流水线上的工位 |
| **闸门** | 机器自动检查产物格式、内容、证据是否合格，不合格不放行 | 质检门 |
| **里程碑** | 3 个必须由人确认的阶段：MV1 验证方案确认、MV2 平台冻结、MV3 验证签核放行 | 客户验收节点 |
| **裁决** | 需要人拍板的方向或数值决定，点选后入库成为正式依据 | 签字决策 |
| **交付包** | 开发侧导出的只读设计资料包（`MANIFEST.yaml` + 文档 + 抽取件 + RTL/网表） | 上游给的图纸 |
| **运行记录（R 号）** | 每次仿真/覆盖率/门级运行的证据，任何"通过"都必须指向 R 号 | 化验单 |

智能体的"工作记忆"不是聊天记录，而是磁盘上的**事实源**：

- `framework/flow_model.yaml`：停点、角色、闸门、动作策略表、里程碑定义的唯一事实源；
- `<sys>/state.json`：这个验证实例的进度、裁决、问题、运行记录（只由引擎命令写入）；
- `<sys>/events.jsonl`：所有自动流转的事件日志；
- `<sys>/<sys>_brief.md`：给你看的简报。

---

## 3. 人和智能体怎么分工（最重要的一节）

**你只需要做三件事：**

| 你的动作 | 什么时候发生 | 你要做什么 |
|----------|--------------|------------|
| **决策点选** | 出现方向性选择、数值、冲突、回修升级、红线时（出现即报，不攒批） | 在智能体给出的选项里选一个（选项里一定包含"推迟决定"） |
| **里程碑确认** | MV1 / MV2 就绪时 | 读一份审阅包，回答"通过"或"不通过 + 理由" |
| **MV3 终端照抄** | 验证签核放行时 | 在终端照抄一句确认语句（唯一保留的终端动作） |

**其他全部由智能体自动完成**：读交付包、写验证计划、搭平台、写约束/参考模型/覆盖率/用例、跑仿真与回归、记运行记录、生成报告、推进状态、级联退回、复核恢复……你不需要回答"这一步走完了没有"，也不需要手工改状态。

用人话说，流程是这样循环的：

```text
       你                                    智能体（主持者）
        │                                        │
        │  1. 给交付包 / 说一句"继续验证 xxx"      │
        ├───────────────────────────────────────►│
        │                                        │  2. 读 AGENTS.md、rules/、status
        │                                        │  3. 按角色技能干活（可派子智能体并行）
        │                                        │  4. 每个工作包后跑 tick
        │                                        │     自动：闸门检查 / 审查 / 记录 / 推进
        │                                        │
        │  5. 只在"需要开发者"清单出现时被打断 ◄──┤
        │     - 点选一个选项（或选"推迟决定"）     │
        │     - 里程碑读审阅包，回答通过与否       │
        ├───────────────────────────────────────►│
        │                                        │  6. 点选即入库，继续往下推
        │                                        │
        ▼                                        ▼
              直到 MV3 签核放行：16 个停点全部完成、证据冻结
```

设计原则只有一句：**人只做判断，机器负责证据。**

- 你不回答"做完了吗"，只回答"选哪个"和"这一阶段成果认不认"；
- 降低验收标准的动作（下调覆盖率阈值、带违例送审等）**永不自动**，必须由你点选入库；豁免只引用已入库的方向/数值裁决——指纹类发现不可豁免，其余发现豁免须带有效方向/数值裁决号；
- 自动流转不打断你，但会写进事件日志与简报，里程碑时集中过一遍，**不打断不等于不透明**。

> 团队模式：大型项目可以让主持者把工作包派给多个子智能体并行做（每个文件同一时间只有一个写入者）。规则见 `rules/team.md`，对本框架的使用方式没有影响。

---

## 4. 安装与环境

### 4.1 最低要求

- Python ≥ 3.9（本机验证过 3.14）
- `pyyaml`

```bash
cd ~/Desktop/asic_verif_agent          # 或你实际放框架的目录
pip install -r requirements.txt
python3 script/framework.py doctor    # 自检 Python / PyYAML / 工具链剖面
```

`doctor` 输出"结论：通过"即可。

### 4.2 EDA 工具链

工具与主机**只**在 `toolchain/profiles/` 里声明，框架不写死任何厂商命令。当前有两个剖面：

| 剖面 | 用途 |
|------|------|
| `local_verif` | 本机离线（默认激活）：没有 EDA 工具，只能跑框架、文档、闸门与生成器自检 |
| `wsl_eda_verif` | 远程 EDA 机模板（SSH + VCS + UVM 1.2）：把剖面里的 ssh 主机/账号/镜像根/license 占位值换成你的环境，即可真编译、真仿真、真覆盖率（占位值逐项清单见 4.3） |

切换剖面只需改 `toolchain/active` 这个文件，里面写剖面目录名，例如：

```bash
echo local_verif > toolchain/active      # 离线开发框架本身
echo wsl_eda_verif > toolchain/active    # 跑真仿真
```

> 没有 EDA 也能用这个框架：写计划、搭平台骨架、生成 RAL、做闸门检查都不需要仿真器；只有"跑起来出证据"才需要。

### 4.3 导入后需要重新配置的清单

本仓库是原始框架**去除个人与环境信息**后的公开版本：主机名、账号、license 地址
一律不进库，仓库里出现的 `YOUR_EDA_HOST`、`YOUR_USER`、`/home/YOUR_USER`、
`27000@LICENSE_HOST`、`/path/to/...` 全部是占位符。默认剖面 `local_verif` 不需要
任何配置，克隆下来即可跑 4.1 的 `doctor` 与第 5 节的自检；要用到哪些能力，就按下表配对应的行：

| 要做什么 | 配哪里 | 怎么配 |
|----------|--------|--------|
| 切换剖面 | `toolchain/active` | 默认 `local_verif`（离线自检）；跑真仿真改成 `wsl_eda_verif` |
| 接你自己的远端 EDA 机 | `toolchain/profiles/wsl_eda_verif/profile.yaml` | 把 `ssh_alias`、`account`、`mirror_root`、`license` 四个占位值换成你的环境；再核对 `tool_root`、`expect_versions` 与 `eda_mcp.verdi_home` 的工具版本路径是否与你的机器一致 |
| 重新生成 `.mcp.json` | 仓库根（不随库分发，已被 `.gitignore`） | 剖面配好后跑 `python3 script/framework.py hosts` 按当前剖面重新生成，MCP 客户端经它经 SSH 拉起远端 eda-mcp；`local_verif` 下不会生成、也不需要 |
| 安装远端 eda-mcp | 远端 EDA 机 | `python3 script/framework.py eda-mcp install`（源码随库分发，直接安装）；stdio 传输零依赖、离线机可用，只有走 HTTP 传输才需要先在有网机器上跑 `toolchain/eda-mcp/install/fetch-vendor.sh` 取官方 SDK wheel |
| 导入你自己的设计交付包 | `handoff/`（库里只有 README，无真实交付包） | 在设计侧仓库用 `python3 tools/handoff_export.py …` 导出，再按第 5 节第 3 步导入并 `package … check` |
| （可选）换成你自己的署名 | `framework/hosts/render.py` 的 `AUTHOR_LINE`、`LICENSE` | 改源文件后重跑 `python3 script/framework.py hosts` 让生成物同步；不改也不影响运行（见第 13、14 节） |

> 这份清单与剖面注释一致：主机相关的值只进剖面（`toolchain/profiles/`），不进
> 框架代码。所以换机器、换账号永远只改剖面一处，框架本身与验证实例不用动。

---

## 5. 第一次使用：5 分钟跑一遍

### 第 1 步：框架自检（30 秒）

```bash
python3 script/framework.py selftest
# 期望最后一行：SELFTEST PASS（条数动态，以输出为准）
```

这一步验证引擎、闸门、生成器、状态机都正常。

### 第 2 步：新建你自己的验证实例（30 秒）

```bash
python3 script/framework.py init mydut
python3 script/framework.py status mydut
```

`init` 会创建 `mydut/` 目录、初始 `state.json`、简报与事件日志。`status` 会显示当前位置（停点 1：验证输入与功能点拆解）、产出路径、规则文件、下一条命令。

### 第 3 步：导入设计侧交付包（真实验证需要）

交付包由设计侧仓库导出（用本仓库自带的导出工具，只读你的设计目录）：

```bash
# 在设计侧导出（plan/rtl/signoff 三级；--dut 可只抽单个模块）
python3 tools/handoff_export.py --dev-root /path/to/your_design_sys --level plan --out handoff
python3 tools/handoff_check.py handoff/H-*/

# 在本框架侧导入并校验
python3 script/framework.py package mydut import --package handoff/H-* --scope module --dut mydut
python3 script/framework.py package mydut check
```

> 没有交付包时，可以先跑框架自检、写计划文档、搭平台骨架；真实仿真必须从 plan 级包开始。导入声明写在 `input/<sys>_handoff.yaml`（import 命令负责生成/更新）。

### 第 4 步：交给智能体开工（推荐方式）

在 DeepSeek Harness 里打开这个目录，智能体会自动读取 `AGENTS.md` 作为常驻入口。你只需要说一句：

```text
请按 AGENTS.md 的规则继续 mydut 的验证。
先运行 python3 script/framework.py status mydut，
按"可推进的工作 / 需要开发者"两张清单行动；
需要我拍板的地方逐条列出选项（含"推迟决定"）。
```

之后每轮你只需要看它给出的**简报**和**两张清单**，必要时点选或确认里程碑。也可以随时说：

- `继续`：让智能体继续推进（它会先跑 `tick`）；
- `现在到哪了？`：让它跑 `status` 并用停点名字汇报；
- `安静点，攒到里程碑再叫我`：让它把非红线事项攒批（红线仍会立刻打断你）。

### 不想用智能体？也可以全手工

框架所有动作都是普通命令行，`skills/` 与 `rules/` 就是给人读的岗位卡与规则。按第 10 节的命令速查逐条执行即可，只是没有智能体替你干活和自动推进。

---

## 6. 一次完整验证的 16 个停点

停点用"行号"称呼，但交流时建议用名字。每个停点在内部是一个四状态机：

```text
未开始 ──tick 自动启动──► 进行中 ──判据齐备──► 已送审 ──► 完成（审核通过）
   ▲                          ▲                                       │
   └────────── 指纹失效 / 主动退回 / 里程碑驳回 ──────────────────────┘
```

- **指纹**：停点产物 + 声明的输入（本实例文件 + 当前交付包）的摘要。产物或交付包一变，`tick` 自动把已定稿停点退回并按依赖闭包级联下游——不用你记"改了 A 要不要重做 B"。
- **`tick`**：把状态机按四相位推进到不动点：① 指纹失效退回并级联；② 依赖已定稿的未开始停点自动启动；③ 判据齐备的停点自动完成或置"待里程碑"；④ 被级联的停点尝试复核恢复。
- **`advance`** 只保留两种人主动干预：主动退回（`--to 进行中`）和带违例送审（`--to 已送审 --allow-violation`，必须带已入库裁决号）。

三个阶段与 16 个停点：

### 阶段一：规划（MV1 验证方案确认，阻塞停点 4）

| 行 | 停点名字 | 角色 | 主要产物 |
|----|----------|------|----------|
| 1 | 验证输入与功能点拆解 | `v_plan` | `input/{sys}_input.md`、`vplan_doc/{sys}_vplan.md`（功能点清单） |
| 2 | 验证方案与环境架构 | `v_plan` | `env_doc/{sys}_env_arch.md`（层次、接口、通过准则、覆盖率目标） |
| 3 | 用例规划与追溯矩阵 | `v_plan` | `vplan_doc/{sys}_case_plan.md`、`vplan_doc/{sys}_trace_matrix.md`（生成物） |

> **MV1 里程碑**：智能体出一份审阅包 `milestone_MV1.md`，你读完点选"通过"；不通过就给理由，它会转成问题并退回对应停点。

### 阶段二：平台（MV2 平台冻结，阻塞停点 12）

| 行 | 停点名字 | 角色 | 主要产物 |
|----|----------|------|----------|
| 4 | 平台骨架与 IO 接口/连线 | `v_env` | `testbench/{dut}/`（if / tb_pkg / sim_top / agent / env / comp / tc / cov / rand / stub） |
| 5 | 随机约束输入与确认 | `v_rand` | `vplan_doc/{sys}_rand_input.md`（确认属**决策点选**） |
| 6 | 随机约束实现 | `v_rand` | `testbench/{dut}/rand/`、`vplan_doc/{sys}_rand_spec.md` |
| 7 | 组件实现与参考/比对/断言接入 | `v_refm` | `env_doc/{dut}_*.md`、`testbench/{dut}/comp/`、`model/` |
| 8 | 寄存器模型生成与嵌入 | `v_ral` | `regmodel/{sys}_ral_pkg.sv`（生成物）、`env_doc/{sys}_ral_spec.md` |
| 9 | 覆盖率计划与模型 | `v_cov` | `cov_doc/{sys}_cov_plan.md`、`cov_doc/cov_map.yaml` |
| 10 | 用例编写 | `v_env` | `testbench/{dut}/tc/` |
| 11 | 平台自测（pre-RTL） | `v_regress` | `evidence/{sys}_tb_selftest.md`、`debug_doc/{sys}_tb_debug_map.md` |

> **MV2 里程碑**：平台冻结。智能体出 `milestone_MV2.md`，你点选"通过"后才能进入 RTL 级仿真。

### 阶段三：回归与签核（MV3 验证签核放行）

| 行 | 停点名字 | 角色 | 主要产物 |
|----|----------|------|----------|
| 12 | 冒烟与平台准入 | `v_regress` | `evidence/{sys}_smoke_report.md` |
| 13 | 回归与缺陷闭环（长随机 + 用例记录） | `v_regress` | `regress_doc/{sys}_regress_plan.md`、`evidence/{sys}_regress_report.md` |
| 14 | 覆盖率收集与增强 | `v_cov` | `evidence/{sys}_cov_report.md` |
| 15 | 网表仿真（GLS） | `v_gls` | `regress_doc/{sys}_gls_plan.md`、`evidence/{sys}_gls_report.md` |
| 16 | 验证签核 | `v_signoff` | `signoff/{sys}_verif_signoff.md`、`milestone_notes/MV3.md` |

> **MV3 里程碑**：唯一需要你在终端照抄确认语句的里程碑。签核记录冻结 RTL/网表、TB、参考模型、golden、工具与 UVM 版本五元组。

交付包级别：handoff 闸门只在停点 1（plan）/12（rtl）/15（signoff）声明，其余停点不做交付包分档。换包会自动触发指纹级联重推。

---

## 7. 智能体每轮输出怎么看

智能体每轮的核心命令是两条：`status`（在哪、要做什么）和 `tick`（推进一步并给两张清单）。你要看的主要是**两张清单**：

```text
子系统 mydut
所处：停点 4 平台骨架与 IO 接口/连线（进行中）
下一停点：平台骨架与 IO 接口/连线（行 4，进行中，角色 v_env）
产出：testbench/{dut}/
规则：rules/roles/v_env.md
下一条命令：
python3 script/framework.py gate mydut --stop 4
可推进的工作：
- 生成平台骨架并按规格填写环境架构
- 停点 4 闸门未过：缺 sim_top 例化
需要开发者：
- （无：不等你裁决）
数值用 toolbox fx 计算。EDA 用 run。长文见 rules/methodology.md。
```

（上面是示意输出，实际条目由当时的产物与闸门结果生成。）

- **可推进的工作**：智能体自己能做的，它通常会直接做掉，不需要你操心；
- **需要开发者**：只有这里出现条目时，才需要你出面。可能是：点选裁决、里程碑确认、关闭需要取舍的阻断问题、MV3 终端照抄等；
- 每个停点的**显示状态**有：未开始 / 进行中 / 已送审 / 待里程碑（Mn）/ 完成（审核通过）。"待里程碑"表示除了你确认之外其它判据都齐了。

另外两个常用入口：

```bash
python3 script/framework.py status <sys> --brief   # 只看"需要你做的 + 自上一里程碑以来"
python3 script/framework.py status                 # 列出仓库内所有验证实例
```

---

## 8. 你什么时候会被叫到，怎么回答

人机交互只有三条通道，且每个动作属于哪一类由 `framework/flow_model.yaml` 的动作策略表唯一决定（`AGENTS.md` 里能看到生成好的表）。

### 8.1 决策点选（最常见）

智能体会这样问你：

```text
需要你确定（选一个，或说明理由）：
A. 随机约束采用对称域，排除 -2^(W-1)
B. 保留全范围，负最小值按无效输入处理并加断言
C. 推迟决定（等到停点 4 再定）
```

你直接回答 `A`、`B` 或 `C` 即可。回答后点选即入库，生成正式裁决号（如 `D2-001`），**不会再追问"是否确认"**。

几个常见的领域决策：随机约束输入与确认（停点 5）、参考模型/C 模型接入方式接受（停点 7）、覆盖率阈值下调（停点 14）、网表仿真时序违例豁免（停点 15）、调试回修升级（L2/L3）。这些都不会自动替你决定。

### 8.2 里程碑确认（三次）

- **MV1 / MV2**：智能体给你一份审阅包（`<sys>/milestone_MV1.md` / `MV2.md`），里面有覆盖停点、闸门结论、审查记录、待决问题。你回答"通过"或"不通过 + 具体理由"。
- **MV3**：唯一需要在终端照抄确认语句的里程碑，例如：
  ```bash
  python3 script/framework.py milestone mydut confirm --id MV3 \
    --confirm "确认 mydut 验证签核放行（MV3）通过"
  ```

### 8.3 其余动作全自动（不需要你）

闸门检查、独立审查记录、运行记录、停点自动完成、指纹级联、复核恢复、调试事项闭合（L0/L1）、走查标记收割、git 快照（如仓库启用）等，都写进事件日志与简报，不打断你。

---

## 9. 三条硬不变量：为什么它糊弄不了你

智能体可以很勤快，但不能自说自话。框架用三条硬不变量卡住"假通过"：

| # | 不变量 | 判据 |
|---|--------|------|
| 1 | **无运行记录不判通过** | 任何"通过"必须指向 `run` 生成的运行记录号（R 号）；文档自报数字、手抄日志、截图都不算证据 |
| 2 | **无独立 oracle 不判通过** | 每个功能点至少一个独立检查器（scoreboard / SVA / golden / C 模型），且检查器与 DUT 不同源 |
| 3 | **无冻结五元组不签核** | 签核时 RTL/网表摘要、TB 摘要、参考模型/C 模型摘要、golden/数据摘要、工具 + UVM 版本齐备且与运行记录一致 |

此外，**红线动作永不自动**：里程碑确认、方向/数值裁决的改写与撤回、需要取舍的阻断问题关闭、带违例送审、下调覆盖率阈值、修改动作策略表等，必须由你点选或终端确认。这些定义在 `framework/flow_model.yaml` 的 `actions:` 表里，是唯一事实源。

---

## 10. 命令速查

> 所有命令都在框架根目录执行；`<sys>` 是验证实例名。完整命令面以 `python3 script/framework.py --help` 为准。

### 日常（看进度、推进）

```bash
python3 script/framework.py status <sys>            # 当前位置 + 两张清单
python3 script/framework.py status <sys> --brief    # 只给开发者看的简报
python3 script/framework.py tick <sys>              # 推进到不动点 + 两张清单（每个工作包后跑）
python3 script/framework.py gate <sys> --stop N     # 单停点闸门（未注册闸门名 fail-closed）
python3 script/framework.py advance <sys> --stop N --to 进行中   # 主动退回
```

### 实例与交付包

```bash
python3 script/framework.py init <sys>                                  # 新建验证实例
python3 script/framework.py package <sys> import --package <包目录>      # 导入交付包
python3 script/framework.py package <sys> check                         # 校验包完整性/级别匹配
python3 script/framework.py package <sys> show --package <包目录>        # 看包内容
```

### 生成骨架

```bash
python3 script/framework.py tb-gen <sys> --dut <dut>    # UVM 平台骨架 + 调试地图骨架
python3 script/framework.py ral-gen <sys> --dut <dut>   # 从寄存器表生成 RAL 骨架
python3 script/framework.py new-doc <sys> --stop N      # 按章节模型生成文档骨架
python3 script/framework.py replay-gen <sys> --case ID  # 由失败快照生成回放用例
```

### 运行与调试（真仿真需要可用剖面）

```bash
python3 script/framework.py run sim --sys <sys> [--seeds N] [--detach]
python3 script/framework.py run selftest --sys <sys>     # 平台自测（pre-RTL）
python3 script/framework.py run smoke --sys <sys>
python3 script/framework.py run regression --sys <sys> --detach
python3 script/framework.py run coverage --sys <sys>
python3 script/framework.py run gls --sys <sys>
python3 script/framework.py run jobs                     # 后台作业
python3 script/framework.py run wait --job <作业号>
python3 script/framework.py dbg <sys> waves|signals|... # 调试取证据（先读调试地图）
```

### 裁决 / 问题 / 审查 / 里程碑

```bash
python3 script/framework.py problem <sys> add --kind 待裁决 --options "A|B|C" --stop N --text "..."
python3 script/framework.py decision <sys> commit --from I00x --pick A --kind 方向
python3 script/framework.py review <sys> record --stop N --author <派工号> --reviewer <派工号> --report report/<文件>.md
python3 script/framework.py milestone <sys> show --id MV1|MV2|MV3
python3 script/framework.py milestone <sys> confirm --id MV1 --pick 通过
python3 script/framework.py summary <sys> add --text "小结"
```

### 维护框架本身

```bash
python3 script/framework.py selftest      # 框架自检（条数动态，以输出为准）
python3 script/framework.py doctor        # Python / PyYAML / 剖面自检
python3 script/framework.py hosts         # 从唯一事实源重生成 AGENTS.md / rules/steps.md / skills
python3 script/framework.py fx tol '<W,I,t>'  # 位宽/定点/容差计算（文档数值只粘贴它的输出）
```

### 数值纪律

位宽、定点、容差、地址容量只使用 `framework.py fx` / `fx tol` 的输出，验证文档不手算。仿真、覆盖率、门级、DPI、回归一律走 `run`，不要把厂商命令写进文档或平台代码（工具命令只属于 `toolchain/profiles/`）。

---

## 11. 目录结构

```text
asic_verif_agent/
├── AGENTS.md                    常驻入口（生成物；智能体开工先读它）
├── README.md                    本文件
├── LICENSE                      MIT
├── requirements.txt
│
├── framework/                   引擎
│   ├── flow_model.yaml          16 停点 / MV1–MV3 / 动作策略表（唯一事实源）
│   ├── templates/chapters.yaml  文档章节模型（唯一事实源）
│   ├── hosts/                   AGENTS.md / rules/steps.md / skills 的源与渲染器
│   ├── engine/                  tick、状态机、裁决、审查、里程碑、运行、签核
│   ├── gates/                   各域闸门（未知闸门名 fail-closed）
│   └── tests/                   框架自检用例（selftest）
│
├── script/framework.py          统一命令行入口
├── rules/                       方法论、域规则、角色卡、审查卡、文档模板
├── skills/                      角色技能卡（生成物，源在 framework/hosts/）
├── tb_uvm_common/               UVM 公共层（宏 / 基类 / 时钟复位接口）
├── tools/                       交付包导出/校验、RAL 生成、replay 生成
├── toolchain/                   工具链剖面与驱动（唯一出现 EDA 命令的地方）
├── handoff/                     交付包输出目录（tools/handoff_export.py 的 --out 默认值）
│
└── <sys>/                       你新建的验证实例（init 生成）
    ├── state.json               进度/裁决/问题/运行记录（引擎写，人工勿改）
    ├── events.jsonl             事件日志
    ├── input/ vplan_doc/ env_doc/ cov_doc/ debug_doc/ regress_doc/
    ├── testbench/ model/ regmodel/ cases/
    └── evidence/ report/ signoff/ milestone_notes/
```

---

## 12. 常见问题

**Q1：我没有交付包，能先用起来吗？**
能。先跑 `selftest`、读 `rules/` 与模板；真实验证需要设计侧导出 plan/rtl/signoff 三级交付包（第 5 节第 3 步）。

**Q2：本机没有 EDA / UVM 工具怎么办？**
把 `toolchain/active` 设成 `local_verif`，框架、文档、闸门、生成器都能跑；只有 `run sim/coverage/gls/regression` 需要真实剖面（如 `wsl_eda_verif`，走 SSH + VCS）。换主机只改剖面，不改规则和平台代码。

**Q3：智能体为什么反复问我同一个问题？**
不会。你的点选会立即入库成正式裁决号，之后以裁决为准，不再追问"是否确认"。如果确实又问，说明是另一个决策点，让它指出裁决号即可。

**Q4：我不同意智能体的结论怎么办？**
说"不通过"（里程碑 reject）或要求它主动退回（`advance --to 进行中`）；也可以在决策点选另一条路。**不要手改 `state.json`**：手工改会被 `state verify`/指纹检查拦下，且丢失可审计性。

**Q5：我改了产物或交付包，要手动把后续停点退回去吗？**
不用。`tick` 按指纹自动退回并级联下游，还会尝试复核恢复。你只需要说"继续"。

**Q6：`state.json`、`events.jsonl`、生成物能手改吗？**
不能。`state.json` 只由引擎命令写；RAL、平台骨架、追溯矩阵、签核记录等生成物只改生成器再重生成，产物头部标着"生成物，请勿手改"。

**Q7：为什么框架的脚本和文档都带作者信息？**
便于追溯维护者与改动责任人。作者：vick，邮箱：ykun@yk9811.com。覆盖范围是框架自身的脚本与文档（`framework/`、`script/`、`tools/`、`toolchain/`、`tb_uvm_common/`、`rules/`、`skills/` 以及根目录文档）；验证实例目录 `<sys>/` 属于运行数据，不标作者。生成物（`AGENTS.md`、`rules/steps.md`、`skills/`）的作者行由 `framework/hosts/render.py` 统一带入，要改作者信息请改源文件而不是手改生成物。

**Q8：停点编号和名字怎么叫？**
对外沟通优先用名字，例如"行 2（验证方案与环境架构）"；首次提编号时带名字，之后只用名字。编号只留在命令、状态字段和文件名里。

---

## 13. 给维护者：改框架的正确姿势

1. **唯一事实源**：
   - 停点 / 角色 / 闸门 / 动作策略表 / 里程碑 → `framework/flow_model.yaml`
   - 文档章节与表头列 → `framework/templates/chapters.yaml`
   - 常驻入口、停点执行索引、角色技能 → `framework/hosts/standing.md`、`framework/hosts/steps.md`、`framework/hosts/roles.yaml`
   - 角色与域规则正文 → `rules/**`（手写源）
2. **生成物不手改**：`AGENTS.md`、`rules/steps.md`、`skills/**`、`.mcp.json` 由 `python3 script/framework.py hosts` 生成；改了源再整体重生成。
3. **改完必跑自检**：`python3 script/framework.py selftest` 应输出 `SELFTEST PASS`（条数动态，以输出为准）；`hosts` 前后可以用 `framework/tests/test_hosts.py` 对照。
4. **写入纪律**：文档、代码、规则与 `state.json` 只用宿主的文件工具（`read`/`edit`/`write`）改，不用 `sed`/`awk`/`python`/`perl` 或 `cat`/`tee` 重定向改写；脚本只允许生成**全新的派生物**。
5. **作者信息维护**：
   - 手写脚本与文档：文件头已带作者块（脚本为注释，文档为标题下引用行）；
   - 生成物：作者行由 `framework/hosts/render.py` 的 `AUTHOR_LINE` 与 `standing.md` / `steps.md` 源带入；
   - 要换作者或补充信息，改这些源之后重跑 `hosts`，不要手改生成物。

---

## 14. 作者

- **作者**：vick
- **邮箱**：ykun@yk9811.com

框架自身的脚本代码与文档均带有作者信息注释：文档类文件在标题下用引用行标注，脚本类文件在文件头用注释标注；验证实例目录 `<sys>/` 的运行数据不标作者。发现问题或需要扩展，请联系作者。
