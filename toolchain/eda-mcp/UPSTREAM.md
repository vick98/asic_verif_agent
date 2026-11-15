# eda-mcp 源码来源与保有方式

本目录是 `eda-mcp` 的源码并入点（本验证框架的观察面依赖：`framework/eda_mcp.py`
按 `toolchain/eda-mcp/src` 算源码摘要，与远端 `SOURCE_DIGEST` 比对）。

## 来源

`eda-mcp` 原是独立的 MCP 服务项目（VCS·nLint·DC·PT 全部作业化、FSDB 波形
观察面）。并入本框架时在上游提交基础上带入了一批本框架需要的本地增量
（`wave_extract`、工具组开关、`-s` 显式通配、翻转段摘要、位宽截断显式化、
`signals --as-args`、`wave --json` 带图、去主机化等），本框架的 `dbg`
（`dbg wave --summary flip`、`dbg signals --as-args`、`wave_extract` 导出）
依赖其中多项。

## 保有方式

**自并入起，以本仓库 `toolchain/eda-mcp/` 为唯一来源**：本目录的后续修改只在
本仓库进行，且一律使用宿主的 `read`/`edit`/`write` 文件工具。

未随附的内容：`__pycache__/`、编译产物 `src/eda_mcp/native/fsdbq` 与
`src/eda_mcp/native/*.o`、`install/site/`、`install/vendor/*.whl`
（`install/vendor/.gitkeep` 保留）。这些路径已在仓库根 `.gitignore` 中登记。

主机相关的值不进本目录：只在剖面 `toolchain/profiles/<name>/profile.yaml` 的
`eda_mcp` 字段，启动时经 `EDA_MCP_*` 环境变量传入。

## 本地增量（相对并入时上游）

| 项 | 文件 | 内容 |
|----|------|------|
| 解释器选择 | `install/install.sh` | 不再假定 PATH 里的 `python3` ≥ 3.9：新增解释器选择块（优先 `EDA_MCP_PYTHON`，其次 `python3`，再退 `python3.13`…`python3.9`），选中者以**绝对路径**写进启动器，运行时不依赖远端 PATH。实测踩过：有的远端机缺省 `python3` 是 3.6.8，而系统备有 `/usr/bin/python3.11` |
| libz 探测 | `install/install.sh` | 未显式 `--zlib` 时按常见布局探测 `libz.so.1`（`/lib/x86_64-linux-gnu`、`/usr/lib/x86_64-linux-gnu`、`/usr/lib`、`/lib64`、aarch64），取第一个存在的绝对路径传给 make；都不存在才报错。实测踩过：有的远端机 libz 在 `/usr/lib/libz.so.1`，而 Makefile 只探 `/lib/x86_64-linux-gnu` |

两条增量都不影响 `SOURCE_DIGEST`——摘要只覆盖 `src/`（`framework/eda_mcp.py` 的
`source_digest`），不含 `install/`。

## 与远端安装的关系

`eda-mcp` 以源码形式随本仓库分发；远端 EDA 机上通过
`python3 script/framework.py eda-mcp install` 安装到剖面 `eda_mcp.prefix`
指定的前缀（默认 `~/.local/opt/asic_verif_agent/eda-mcp`；前缀不等于
`~/.local`，也不得位于 `mirror_root` 之内——rsync --delete 会删掉）。

安装后 `framework/eda_mcp.py` 按 `toolchain/eda-mcp/src` 计算源码摘要，与远端
`SOURCE_DIGEST` 比对（`doctor --mcp`、`dbg` 会话检查）。因此约定：

- 改 `src/` 之后，重跑 `python3 script/framework.py eda-mcp install` 重写远端
  `SOURCE_DIGEST`，本地与远端即恢复一致；
- 只改 `install/` 不触发摘要失配。
