# 波形渲染（WaveDrom JSON）

> 作者：vick · 邮箱：ykun@yk9811.com

调试顺序是"先日志、再复现、再波形"（见 `rules/debug.md`）。本文只讲**波形那一步**的渲染规则：波形数据用 WaveDrom JSON 描述，由 Waveform Render 插件（或 wavedrom.com 在线渲染）画成时序图，用来在规格文档里表达接口时序、握手节奏与流水关系，也用来对照调试时看到的节拍。JSON 结构、字段与字符表与开发框架一致。

## 生成与落点

`python3 script/framework.py dbg <sys> wave --case N -s <信号>... -t 0ns -c 16`（窗口也可用 `--start/--end`）从 FSDB 取值并输出 WaveDrom JSON，落 `<sys>/work/dbg/`：

- `<sys>/work/dbg/case<N>_<标签>.json`——每次导出带用例号与信号标签；`--case N` 的用例号与 `dbg <sys> signals` 的编号一致。
- 关键信号清单来自 `debug_doc/{sys}_tb_debug_map.md` 的 `// DBG:` 锚点，不临时猜信号名。
- 生成命令、镜像新鲜度与 FSDB 两个坑（`+nolibcell`、`-fno-lto`）写在 `rules/debug.md`；本文只规定"怎么渲染、字段什么意思"。
- 调试默认走这条导出路线，不往 testbench 里插探针；确需 TB 探针时只允许 `//DBG_BEGIN` 与 `//DBG_END` 之间的临时块（见 `rules/debug.md`）。

### 长窗口：翻转段摘要

窗口一长（上千周期），`wave` 字符串每周期一个字符，读它等于人工解码。要"恒值判读 / 翻转定位"时用摘要模式：

```text
python3 script/framework.py dbg <sys> wave --case N -s <信号>... -t T -c C --summary flip
```

- 每个信号给**翻转段** `[起, 止] 值`——段内恒定，只列翻转时刻，信息密度远高于逐字符。
- 段落落 `<sys>/work/dbg/case<N>_<标签>_segments.json`（含 `window`/`clock`/`segments`/`width_truncated`），波形图仍写 `case<N>_<标签>.json`。
- 默认不带摘要；翻转次数多时远端会给出 `summary_hint` 提示。

### 取信号全名：`signals --as-args`

```text
python3 script/framework.py dbg <sys> signals --case N --pattern '*_valid' --as-args
```

输出形如 `-s tb.dut.u.i_valid -s tb.dut.u.o_valid`，可直接拼进上一条 `wave` 命令。`-s` 本身也支持显式通配（含 `*` `?` `[` 的项按信号名展开）。

### 超宽信号会被截断

多 bit 数据标签只保留**低 32 bit**（超过时标签写成 `..xxxxxxxx`）。导出结果有 `width_truncated`/`label_truncated` 标出，别把被截断的标签当完整值用；波形文件路径以 run 输出与 `dbg signals` 的结果为准。

## 基本结构

```js
{ "signal" : [
    [ "组名", {信号对象1}, {信号对象2} ],   // 数组首元素为组名，组可嵌套
    {},                                     // 空对象 = 信号间空隙
    { "name" : "信号名", "wave" : "p.01=", "data" : ["A", "B"] }
]}
```

## 信号字段

| 字段 | 说明 |
|------|------|
| `name` | 信号标签 |
| `wave` | 波形字符串，每个字符代表一个周期 |
| `data` | 数据标签数组，与 wave 中 `=` 槽位一一对应 |
| `period` | 信号周期（自然数，1,2,3...） |
| `phase` | 相位偏移：正数 = 向未来偏移，负数 = 向过去偏移 |

## wave 字符速查

| 字符 | 含义 |
|------|------|
| `p` / `n` | 时钟上升沿 / 下降沿（须位于字符串首位） |
| `0` / `1` | 低电平 / 高电平 |
| `=` | 数据值（配合 `data` 显示具体值） |
| `2` ~ `5` | 数据值，分别使用 2~5 号颜色 |
| `x` | 不定态 |
| `z` | 高阻 |
| `.` | 延续上一周期 |
| `\|` | 延续上一周期，并在顶部画空隙 |

## edge 依赖箭头

```js
{ "signal" : [ ... ],
  "edge" : ["a->b 箭头标签文字"] }
```

- 箭头字符串首个字符 = 起点标记，最后一个字符 = 终点标记；倒数第二位为 `>` 产生箭头。
- 形状字符：`-` 横向、`|` 纵向、`~` 曲线、`/` 斜线；`#` 标记箭头标签位置。
- 例：`"a->b"` 直线箭头、`"b-~>c"` 曲线箭头。

## config

| 字段 | 说明 |
|------|------|
| `hscale` | 时序图水平缩放（≥1 的数字） |

详细语法见官方文档：<https://wavedrom.com/tutorial.html>。

## 在验证文档里的用法

- 接口节拍、握手时序、流水关系写进 `env_doc` 的接口/agent 规格章，用 WaveDrom 表达"valid/ready/data 的相对关系"，不贴截图。
- 调试时先按 `rules/debug.md` 的"先日志、再复现"，再用本文渲染；结论挂到 `item` 上，波形文件留在 `work/dbg/`（工具产物，不手工改写，清理对象是 TB 源码里的探针）。
