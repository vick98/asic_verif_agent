# UVM 平台

> 作者：vick · 邮箱：ykun@yk9811.com

验证侧平台规则。基线是 **UVM 1.2 公共 API 子集**：只用 1.2 与 IEEE 1800.2-2020 都稳定、三家仿真器（VCS/Xcelium/Questa）一致支持的能力；实验特性、厂商扩展、已被标 deprecated 的宏不进模板（`uvm_do*` 一类宏不用，统一 `start_item/finish_item`）。平台代码由 `v_env`/`v_refm`/`v_rand`/`v_ral`/`v_cov` 分文件写，写域见 `rules/team.md`。被测 RTL/网表只读，TB 不修改 DUT。

## 目录与编译顺序

```text
testbench/<dut>/
├── <dut>_if.sv           # DUT 接口（含时钟/复位端口、cb_mon）
├── <dut>_tb_pkg.sv       # 平台包：include 全部组件
├── <dut>_tb_cfg.svh      # 配置类（参数单一来源）
├── <dut>_tb_item.svh     # 事务类
├── comp/                 # driver / monitor / sequencer / agent / refm / scoreboard / env
├── seq/                  # sequence 库
├── tc/                   # test、tc_list.svh、tc_factory.svh（生成或静态清单）
├── rand/                 # 随机约束包（v_rand 独占）
├── cov/                  # 覆盖率模型（v_cov 独占）
├── ral/                  # 可选：RAL adapter/block（v_ral 独占，生成物）
├── stub/                 # pre-RTL 自测用 stub DUT
├── data/                 # golden 向量（登记后使用）
└── <dut>_sim_top.sv      # 仿真顶层：时钟复位、DUT 例化、vif 下发、超时
```

- **编译顺序**：公共层包（`tb_uvm_common`）→ `<dut>_if.sv` → `<dut>_tb_pkg.sv`（内部按 cfg → item → driver → monitor → refm → scoreboard → env → cov include）→ `tc/` 内文件 → `seq/` → `ral/`（若有）→ `<dut>_tb_sva.sv`（bind，独立编译单元，排在 DUT 之后）→ `<dut>_sim_top.sv`。顺序写进 `<dut>_tb.f`，不靠隐式依赖。
- **package 依赖单向**：`tb_uvm_common` 不 import DUT 平台包；`<dut>_tb_pkg` import `uvm_pkg` 与公共层；RAL 包 import `<dut>_tb_pkg`（为 adapter 拿 bus item）；`sim_top` import 两者。禁止循环 import。
- 厂商编译参数、UVMDIR、`-assert` 开关只在 `toolchain/profiles/`，不进 `.f` 与规则正文。
- 生成物（骨架、RAL、覆盖率骨架）头部标「生成物，请勿手改」并写重生成命令；生成器与产物同批登记。

## interface 与 virtual interface

- `<dut>_if.sv` 与 DUT 端口一一对应；input 声明赋初值，不得为 X。时钟由公共时钟复位接口 `tb_clk_rst_if` 内嵌生成，周期用公共宏，**禁止在组件或用例里自写时钟生成**。
- `sim_top` 只做一次 `uvm_config_db#(virtual <dut>_if)::set(null, "*", "dut_vif", mo_<dut>_if)`；driver/monitor 经 env 用 `get(this, "", "dut_vif", m_vif)` 取，`get` 失败必须 `uvm_fatal`，不得空指针继续跑。
- monitor 用 `cb_mon`（时钟沿前采样，含 `mon_skew`）采样，避免与 DUT 同时沿竞争；比对窗口由 `m_watch`/`m_cmp_start` 控制，复位与排空期不采样。
- 跨时钟域：每时钟一个接口实例，TB 不生成派生时钟；跨域交互由 DUT 负责。
- **辅助事件端口**（中断、alert、事件型输出等非总线信号）：统一用公共层 `uvm_tb_pins_if #(WIDTH)`（事件式：`drive/sample` 带 oe 使能分离 + `wait_change/wait_level/wait_pulse`，宏族 `TB_PINS_*`/`TB_INTR_*`/`TB_ALERT_*`）。tbgen 按交付包 ports.json 保守识别（仅 DUT 输出方向、名称/说明含 intr/irq/alert/evt/event 关键字、排除握手类），识别到的端口在 sim_top 例化 `u_pins_<端口>`、以 `pins_<端口>_vif` 下发，端口本身仍留在 `<dut>_if` 走 clocking（镜像只读）；识别不到的不生成，留给手写。`tbstruct` 闸门 `C1` 检查已识别端口均已例化连线。

## 组件职责

| 组件 | 职责 | 不做什么 |
|------|------|----------|
| `driver` | 从 sequencer 取 item，按接口时序驱动 DUT 输入；把**已驱动**事务经 analysis port 广播给 refm | 不采样 DUT 输出；不发比对结果 |
| `monitor` | 在 `cb_mon` 采样 DUT 输入/输出，组 item 经 analysis port 送 scoreboard/refm/cov | 不驱动激励；不改 DUT 状态 |
| `sequencer` | item 仲裁与激励流控制 | 不写约束（约束在 item/seq/test 层） |
| `agent` | 封装 driver+sequencer+monitor，可配 `UVM_ACTIVE`/`UVM_PASSIVE`；主动 agent 驱动，被动 agent 只采样 | 不持有 objection；不写 factory override |
| `refm` | 无状态纯函数 `compute(in) -> exp`；输入/输出/拍数/valid 语义写 `refm_spec` | 不做时序等待；不复刻 DUT 实现（独立性见 `rules/refm.md`） |
| `scoreboard` | 期望/实际双通道比对、统一计数与汇总、首错记录、排空检查 | 不自己造时钟/复位/超时；不逐用例打印 RESULT |
| `env` | 组件容器与连接（driver→refm、refm→scb、monitor→scb/cov）；建 RAL 与 predictor | 不用例级 factory override；不写死 seed |
| `sequence` | 场景级约束与激励节奏（`with` 覆盖 item 默认分布） | 不写死配置；不直接操作 DUT 层次 |
| `test`（用例） | 用例主体：选 sequence、配 cfg、raise/drop objection；用例级 factory override 只在这里 | 不自己打印 `RESULT`；不自己写时钟复位/超时 |
| `sim_top` | DUT 例化、时钟复位、vif 下发、用例选择（`+TC=`）、全局超时、RAL 句柄传递 | 不写业务激励 |

连接顺序固定：agent 内部 → env → test；`seq_item_port.connect`、`analysis_export` 与 predictor 连接都在 `connect_phase`。**analysis 广播顺序**：driver 先把已驱动事务广播给 refm，再交给 DUT；refm 期望送 scb 期望 FIFO，monitor 实际送 scb 实际 FIFO。

## phase 与 objection

- 默认只启用 `build_phase`、`connect_phase`、`end_of_elaboration_phase`（拓扑/vif/cfg 必填检查）、`start_of_simulation_phase`（打印 UVM 版本/seed/配置快照、开覆盖率）、`run_phase`（主激励）、`check_phase`（队列残留、多余/缺失事务）、`report_phase`（打 `RESULT` 与失败摘要）；不启用运行时域（reset/configure/main/shutdown），减少跨仿真器差异。
- **objection 只由 test 持有**：`run_phase` 里 `phase.raise_objection(this)` 一次、`drop_objection` 一次，用 `fork…join` 包住 sequence；agent/driver 不持有 objection。排空用 `phase_ready_to_end`。
- 聚合 test（`<dut>_tc_all`）按用例分段 raise/drop，保证每个 `[CASE_END]` 边界可结束；每用例前复位、重下发配置、清 scoreboard 计数、`m_reg_model.reset()`，避免状态污染。
- 超时两层：`uvm_root::set_timeout`（全局 phase 超时）+ 公共 watchdog 宏（防 UVM phase 自身卡死）；超时判 FAIL，禁止组件自写超时块。
- `end_of_elaboration_phase` 做平台自检：vif 非 null、cfg 必填项、拓扑打印、factory 覆盖打印；`start_of_simulation_phase` 打印配置快照供复现。

## factory 与 config_db

- 注册：item/sequence 用 `` `uvm_object_utils ``，component/test 用 `` `uvm_component_utils ``；`type_id::create()` 建对象。基类不注册 factory，具体类注册。
- **覆盖只在 test 里做**：`set_type_override_by_type` / `set_inst_override_by_type`；agent/env 不写 override。覆盖必须可打印（`factory.print()` 进 `factory.log`），失败复现时能看出覆盖了哪些类型。
- **config_db 路径固定**：`sim_top` 用 `"*"` set 时钟复位 vif、DUT vif、平台配置对象；test 用 `"m_env.*"` set 用例 knob；env 向 agent 下发；同一字段不允许 sim_top → test 之外再 set。`get` 失败必须 `uvm_fatal`。
- type 参数必须用 typedef 统一；`config_db` 只传句柄（`uvm_object` 派生配置类），不传大数组值。
- 配置类统一继承公共 `tb_cfg_base`，用例只做 `$cast`；所有可调参数只写在一份 `*_tb_cfg.svh`，别处引用。

## RAL 嵌入

- RAL 由寄存器表生成（`regmodel/`，生成物），并在 `<dut>_tb_pkg` 或独立 RAL 包内编译；env 在 `build_phase` 建 model 并 `build/configure/lock_model`。
- adapter 实现 `reg2bus`/`bus2reg`；predictor `uvm_reg_predictor#(bus_item)` 订阅 monitor 的 analysis port 更新镜像。**不许同时开 `set_auto_predict(1)` 又接 predictor**。
- 前门/后门：前门走总线 sequence；后门用 `hdl_path_root` + `uvm_hdl_*`，路径来自交付包层次与 `ral_spec` 的"后门路径"章。未映射地址访问必须报错（adapter 返回 error response），不得静默丢弃。
- 用例结束前检查镜像一致性（`mirror` 与读回一致）；寄存器覆盖由 UVM 内建 `uvm_reg::include_coverage` 控制，按 `rules/ral.md`。

## SVA bind

- 断言分三层：L1 接口协议断言（`<dut>_if.sv` 内 `assert property`，用 `cb_mon` 采样）、L2 RTL 内建断言（RTL 自带，`-assert` 打开）、L3 平台自检断言（组件内不变式）。
- 每条 `assert` 必须有 `disable iff (!rst_n)` 复位门控与 companion `cover property`（防空过）；断言失败必须计入 scoreboard 计数或 `uvm_error`，不能只 `$display`。
- 断言里不用绝对时间（`#100` 不行，`##[1:100]` 可以）；门级由剖面 `assert_en` 控制 L1 开关。
- `bind` 语句不能放在 package 里；`<dut>_tb_sva.sv` 是独立编译单元，排在 DUT 之后、`sim_top` 之前。
- 断言清单、bind 落点、cover 配套与功能点映射写 `env_doc/{sys}_assert_spec.md`。

## 时钟、复位与超时

| 项 | 做法 |
|----|------|
| 时钟 | 公共 `tb_clk_rst_if` 内嵌生成，周期用公共宏；组件与用例禁止自写时钟 |
| 多时钟 | 每时钟一个接口实例；TB 不生成派生时钟 |
| 复位 | `sim_top` 统一：`rst_n=0` 保持 ≥3 周期 → 释放 → 等 1 周期；用例经 vif 等待复位，禁止自造复位序列 |
| 超时 | 全局 `set_timeout` + watchdog 宏两层；超时 = FAIL；不依赖仿真器超时后的退出行为，剖面 `wall` 兜底 |
| 时间单位 | 全平台 `timescale 1ns/1ps`；门级 SDF 反标需一致 |

## 日志分级与结果协议

| 用途 | 宏/API | verbosity |
|------|--------|-----------|
| 比对失败、协议错误 | `TB_ERROR` → `uvm_error` | `UVM_NONE` |
| 环境错误（vif null、cfg 缺失） | `TB_FATAL` → `uvm_fatal` | `UVM_NONE` |
| 可疑但不失败 | `TB_WARN` → `uvm_warning` | `UVM_LOW` |
| 用例进出、关键状态 | `TB_INFO` → `uvm_info` | `UVM_MEDIUM` |
| 逐事务、逐拍 | `TB_DEBUG` → `uvm_info` | `UVM_HIGH` |
| 失败摘要 | 公共宏 | `UVM_LOW`（任何 verbosity 可见） |

- 禁止裸 `$display`（公共层与 `report_phase` 白名单除外）；`uvm_info` 的 ID 用组件名，不写随机字符串。
- 长随机只打错误与 `[CASE_END]`；全量回归单用例日志有行数预算，超预算记平台问题。

**结果协议不变量**（字符串一字不能改，回归 runner 与闸门按它解析）：

| 协议行 | 含义 | 不变量 |
|--------|------|--------|
| `RESULT : PASS` / `RESULT : FAIL` | 整次仿真的结论 | 只在 `report_phase` 打一行；`fail_cnt == 0` 且 `uvm_err == 0` 且总比对数 > 0 才是 PASS |
| `[CASE_START] <name>` | 用例进入 | 每个用例一次，与 `[CASE_END]` 配对 |
| `[CASE_END] <name> pass=n fail=m` | 用例结束 | 每个用例一次；回归按 `[CASE_END]` 行数核 `cases_run` |
| `TB_ERROR`/`UVM_ERROR` | 单条失败 | 带 CHECK-ID 与期望/实际/seed |
| `COV_GROUP:<group>:<pct>` | 覆盖率组百分比 | 组名与 `cov_map.yaml` 一致 |

一次比对都没有也判 FAIL；进程退出码不作通过依据；用例不自己打印 `RESULT`，由公共层 `report_phase` 统一汇总。判定协议不因换仿真器而改。

## 代码锚点

每个平台文件与关键结构带可 grep、可机械校验的锚点（`debugmap` 闸门按锚点双向核对调试地图）：

| 锚点 | 位置 | 内容 |
|------|------|------|
| `FILE_HEADER` | 每个 `.sv/.svh` 文件头 | 用途、对应规格章节、维护角色、是否生成物、变更记录 |
| `// SPEC:` | 类/模块/检查器/用例/约束/覆盖组上方 | 依据的 `env_doc/` 章节，如 `// SPEC: env_doc/<sys>_env_arch.md §4` |
| `// CHECK-ID:` | 每个检查器/比对节点 | `CK-001`，与 `scb_spec` 的检查器表、调试地图的 CHECK-ID 行一致 |
| `// CASE-ID:` | 每个 test/sequence | `CASE-<MOD>-NNN`，与 `case_plan` 一致 |
| `// testpoint:` | 用例文件头 | 对应交付包测试要点编号（N） |
| `// RAND-ID:` | 每个 constraint 块前 | `R001`，与 `rand_spec` 对账表一致 |
| `// COV-ID:` | covergroup/coverpoint/cross | `CG_ADDR.aligned`，与 `cov_map.yaml` 一致 |
| `// DBG:` | 关键信号/检查点/日志关键字 | 调试地图"调试入口"引用的锚点 |

骨架标记（`骨架未填写`、`REFM_PENDING`、`TODO_SKELETON`）在送审前必须清零；`tbstruct`/`tc`/`refm` 闸门按标记阻断。

## 容差比对（GOLDEN_TOL）

- 与算法数据或定点参考模型比对时，容差用工具算出的 `GOLDEN_TOL`（`fx tol '<W,I,t>'` 输出，需要参考刻度时用 `--ref`），不手写一个与格式无关的整数；容差值放 `*_tb_cfg.svh` 的宏或字段。
- 比对前先按规格定点位宽截取双方数据（有符号按有符号减），差值落在 `±GOLDEN_TOL` 内判 PASS，越界判 FAIL 并打印期望、实际、差值与 CHECK-ID。
- 控制信号（valid/ready 等）不参与容差比较，仍按精确比较。
- 参考数据读取前检查存在性，失败只警告并跳过依赖用例；`testbench/**/data/**` 下被用到的数据都要登记：`golden register --data <文件> --gen <生成脚本> --inputs <输入…>`；已登记数据若生成脚本或输入在登记后改过，报"需重新生成"，旧黄金数据不得继续当有效期望。

## 常见错误

- 自写时钟生成或复位序列；把 objection 放在 driver/agent
- 用 `config_db` 传值数组或用错上下文/类型，`get` 失败不 `uvm_fatal`
- 在 agent 里写 factory override，导致同一 env 在不同用例下行为漂移
- 采样点在 driver 而非 monitor；采样窗口覆盖复位/排空期
- 断言没有 `disable iff` 或 companion cover，失败只 `$display` 不进计数
- 用例自己打印 `RESULT`，或 `[CASE_END]` 按用例数量对不上
- 覆盖组没用 `TB_COV_EN` 隔离，未启用时也改变编译行为
- 把厂商命令/宏写进 TB 或 `.f`；用 UVM 2020 才有的特性
- 平台代码改了不更新调试地图与锚点

## 交付前自检

1. 目录/文件/命名/.f 编译顺序齐；package 依赖单向；生成物有标记与重生成命令
2. vif 经 `config_db` 下发且 `get` 失败 `uvm_fatal`；采样在 `cb_mon`、窗口受 `m_watch` 控制
3. objection 只在 test；每用例 `[CASE_START]/[CASE_END]` 配对；`RESULT` 只在 `report_phase` 一行
4. factory 覆盖只在 test 且可打印；参数单一来源在 `*_tb_cfg.svh`
5. 断言有 `disable iff` 与 cover；RAL 前后门/predictor/adapter 按 `rules/ral.md`
6. 代码锚点（FILE_HEADER/SPEC/CHECK-ID/CASE-ID/RAND-ID/COV-ID/DBG）齐全，调试地图与锚点双向一致
7. 骨架标记清零；容差来自 `fx tol`，控制信号精确比较
