# 宿主投影（DeepSeek Harness）

> 作者：vick · 邮箱：ykun@yk9811.com

角色元数据只在 `roles.yaml`。`render()` 把它写成 DeepSeek Harness 会加载的薄文件，正文只指向 `rules/`，不复制规则。生成命令：`python3 script/framework.py hosts`。

## Frontmatter

- 技能文件 `skills/<role>/SKILL.md` 的 YAML 头必填 `name`、`description`，`name` 与目录名一致。
- 宿主的常驻入口是仓库根的 `AGENTS.md`。
- 点选动作在 DSH 里以对话编号选项呈现；规则正文只写"点选"。
- `roles.yaml` 的 `tools`/`stops` 是派工与测试契约字段，不投影进 `SKILL.md`（技能卡头只有 `name`、`description`）。

## 主持卡（HOSTS）

`render.py` 的 `HOSTS` 只有两张主持卡，覆盖区间由各自里程碑 `covers` 的并集推出：

| id | 标题 | 里程碑 | 覆盖停点 | 必读 |
|----|------|--------|----------|------|
| `host_plan` | 计划与平台主持 | MV1、MV2 | 1–12 | `rules/host/plan.md` |
| `host_run` | 回归与签核主持 | MV3 | 13–16 | `rules/host/run.md` |

主持卡与角色卡一样生成到 `skills/<id>/SKILL.md`，正文由渲染器模板生成并填入动作策略表与停点总表。

## 生成物

- `AGENTS.md`（源 `standing.md`，含动作策略表与停点总表）
- `rules/steps.md`（源 `steps.md`，含停点总表；产物头部标「生成物，请勿手改」）
- `skills/<role>/SKILL.md`（源 `roles.yaml`：9 个验证角色 + `vspec_review`/`tb_review`/`signoff_review` 三张审查卡的角色薄投影）
- `skills/host_plan/SKILL.md`、`skills/host_run/SKILL.md`（两张主持卡，正文模板在 `render.py` 的 `HOSTS`）
- `.mcp.json`（剖面有 `eda_mcp` 配置时按当前剖面生成；没有则不生成，已存在的旧文件不删，逐字节比对见 `framework/tests/test_mcp_config.py`）

`rules/` 下**只有** `rules/steps.md` 是生成物；其余 `rules/**` 是手写源文档，`render()` 一个字节都不写
（生成物齐备与内容校验见 `framework/tests/test_hosts.py::test_render`）。

## 占位标记

`standing.md` 与 `steps.md` 源里的 `<!-- ACTIONS_TABLE -->`、`<!-- STOP_TABLE -->` 由 `render.py`
从 `framework/flow_model.yaml` 生成动作策略表与停点总表；两张主持卡的正文模板也带同一对标记。
标记缺失即报错，不静默退化。
