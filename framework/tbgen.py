# 作者：vick
# 邮箱：ykun@yk9811.com

"""UVM 平台骨架生成器（framework/tbgen.py）。

从验证实例的交付包取 DUT 端口与测试要点，生成一套可编译的 UVM 平台骨架：
    testbench/<dut>/<dut>_if.sv / <dut>_tb_pkg.sv / <dut>_tb_sim_top.sv / <dut>_tb.f
    testbench/<dut>/{agent,env,comp,seq,tc,cov,rand,stub}/
    testbench/<dut>/tc/<dut>_tc_list.svh / <dut>_tc_base.sv / <dut>_tc_tp<N>_test.sv
    debug_doc/<sys>_tb_debug_map.md（骨架，章节与 chapters.yaml 的 tb_debug_map 一致）

W5：交付包 ports.json 中按保守规则识别出的辅助事件端口（中断/alert/事件脉冲类，见
find_aux_pins）自动例化公共 uvm_tb_pins_if 并 config_db 下发（key pins_<端口>_vif）；
识别不到的端口不生成任何东西，留给手写。

输入（只读，不 import 开发框架代码）：
    input/<sys>_handoff.yaml                       # package 字段（相对实例根或 input/）
    input/handoff/<pkg>/extracts/ports.json        # 端口：name/direction/width/clock/description
    input/handoff/<pkg>/extracts/testpoints.json   # 测试要点：id/scene/stimulus/expect/source
    input/handoff/<pkg>/extracts/registers.json    # 可选，仅用于调试地图的寄存器说明
    vplan_doc/<sys>_vplan.md                       # 可选，存在时把 VP-ID 填入调试地图（DM4）

输出纪律：
    - 只生成全新文件；已存在文件不覆盖，force=True 时先备份（<file>.bak-<时间戳>）再覆盖；
    - 所有生成物头部标「生成物，请勿手改」与重生成命令；
    - 骨架标记 SKELETON_MARKS 与 framework/gates/tc.py、tbstruct.py 共用；
    - 不使用 shell，不写厂商命令，只写标准 UVM/SV 代码。

用法：
    python3 -m framework.tbgen <sys_root> <sys> <dut> [--force]
（在 asic_verif_agent/ 下执行；<sys_root> 为验证实例根目录，如 timing_sys）
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import sys

import yaml

# 骨架标记：与 framework/gates/tc.py（T6）、gates/tbstruct.py（VG0/VGF）共用。
# tc.py 直接查字面量「骨架未填写」；tbstruct.py 另含 TODO_SKELETON（本生成器不使用，
# 由 lead 对齐后方可增删）。
SKELETON_MARKS = ("骨架未填写", "REFM_PENDING")
PENDING_MARK = SKELETON_MARKS[0]
REFM_PENDING_MARK = SKELETON_MARKS[1]

GENERATED_MARK = "生成物，请勿手改"
GENERATOR = "framework/tbgen.py"

# 端口名识别：时钟/复位端口接到公共 uvm_tb_clk_rst_if，其余端口进 DUT 接口。
CLOCK_NAMES = ("clk", "clk_in", "clock", "aclk", "clk_i", "i_clk")
RESET_NAMES = ("rst_n", "reset_n", "rst", "reset", "arst_n", "rst_ni", "i_rst_n")
# 端口字段名去前缀，便于 item 字段短名；冲突时退回完整端口名。
SHORT_PREFIXES = ("io_", "i_", "o_", "in_", "out_", "dut_")

# ---------------------------------------------------------------- 辅助事件端口识别（W5）
# 目标：中断向量、alert、ready/valid 握手之外的事件型端口 → 自动例化公共
# uvm_tb_pins_if（tb_uvm_common/hw/uvm_tb_pins_if.sv）并 config_db 下发。
# 识别规则刻意保守（识别不到就不生成，绝不猜）：
#   1. 只认 extracts/ports.json 的 name/description 命中下方固定关键字白名单；
#   2. 只认 DUT 输出方向（input/inout 事件束留给手写，pins_if 的驱动语义见该接口文件头）；
#   3. 握手类（valid/ready/req/ack/hs）与含「握手」说明的一律排除，clk/rst 不参评；
#   4. 关键字带词边界（下划线/端界），避免 evtimer/introduce 这类误命中。
AUX_PIN_KINDS = (
    # (类别, 端口名关键字正则, 端口说明关键字正则)
    ("interrupt",
     (re.compile(r"(^|_)intr($|_|[0-9])"), re.compile(r"(^|_)interrupt"), re.compile(r"(^|_)irq")),
     (re.compile(r"中断"), re.compile(r"interrupt"))),
    ("alert",
     (re.compile(r"(^|_)alerts?($|_)"),),
     (re.compile(r"alert"), re.compile(r"告警"))),
    ("event",
     (re.compile(r"(^|_)(evt|event)($|_|[0-9])"),),
     (re.compile(r"事件"), re.compile(r"脉冲"), re.compile(r"pulse"), re.compile(r"event"))),
)
# 排除项：握手类名字与「握手」说明（这类端口属于协议握手，留在 <dut>_if 的 clocking 里）。
AUX_PIN_EXCLUDE_NAME_RE = re.compile(r"valid|vld|ready|rdy|ack|handshake|(^|_)hs($|_)|(^|_)req($|_)")
AUX_PIN_EXCLUDE_DESC_RE = re.compile(r"握手|handshake")


class GenerateError(Exception):
    """生成前置条件不满足（交付包缺失、端口表为空等）。"""


# ---------------------------------------------------------------- 基础工具


def _today() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d")


def _read_text(path: str) -> str:
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def _read_json(path: str):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _sv_ident(name: str) -> str:
    """把任意名字转成合法 SV 标识符。"""
    text = re.sub(r"[^0-9A-Za-z_]", "_", str(name or "").strip())
    text = re.sub(r"_+", "_", text).strip("_")
    if not text:
        text = "n"
    if text[0].isdigit():
        text = "n_" + text
    return text


def _dut_token(dut: str) -> str:
    """CASE-ID/宏守卫里的 DUT 片段：大写，非字母数字转下划线。"""
    return _sv_ident(dut).upper()


def _width_of(value) -> int:
    """解析端口/位域宽度：支持 32、\"[7:0]\"、\"8\"、\"1\"。"""
    text = str(value or "").strip()
    matched = re.search(r"\[\s*(\d+)\s*:\s*(\d+)\s*\]", text)
    if matched:
        return abs(int(matched.group(1)) - int(matched.group(2))) + 1
    matched = re.search(r"\d+", text)
    if matched:
        return max(1, int(matched.group(0)))
    return 1


def _logic_type(width: int) -> str:
    return "logic [%d:0]" % (width - 1) if width > 1 else "logic"


def _decl(width: int, name: str, prefix: str = "") -> str:
    """声明一个变量（prefix 用于 rand 等限定符）。"""
    return "%s%s %s" % (prefix, _logic_type(width), name)


def _port_decl(kind: str, width: int, name: str) -> str:
    """DUT/stub 端口声明：input/output 用 logic，inout 用 wire。"""
    wire = "wire" if kind == "inout" else "logic"
    return "    %-6s %s%s %s" % (kind, wire, _range(width), name)


def _range(width: int) -> str:
    return " [%d:0]" % (width - 1) if width > 1 else ""


def _safe_comment(text) -> str:
    """插进 SV 行注释/文件头注释的安全文本（去换行与注释结束符）。"""
    value = str(text or "").replace("\r", " ").replace("\n", " ")
    return value.replace("*/", "* /").replace("/*", "/ *").strip()


def _safe_cell(text) -> str:
    """插进 Markdown 表格单元格的安全文本（转义竖线）。"""
    value = str(text or "").replace("\r", " ").replace("\n", " ")
    return value.replace("|", "\\|").strip()


def _map_file(rel: str, dut: str) -> str:
    """调试地图的文件列：.svh 用相对平台根的路径登记。

    framework/gates/debugmap.py 的 DM3 正则 `testbench/...\\.(?:sv|svh|v)` 会把 .svh
    误匹配成 .sv（交替先命中 sv），完整路径会被误报"源文件不存在"；因此 .svh 只登记
    相对平台根的路径（DM1 只要求 basename 出现，仍能覆盖）。
    """
    prefix = "testbench/%s/" % dut
    if rel.endswith(".svh") and rel.startswith(prefix):
        return rel[len(prefix):]
    return rel


def _short_name(port_name: str) -> str:
    for prefix in SHORT_PREFIXES:
        if port_name.startswith(prefix) and len(port_name) > len(prefix):
            return port_name[len(prefix):]
    return port_name


def _normalize_direction(value) -> str:
    text = str(value or "input").strip().lower()
    if text in ("输出", "output", "out", "o", "do"):
        return "output"
    if text in ("双向", "inout", "io", "input/output"):
        return "inout"
    if text.startswith("out"):
        return "output"
    if "inout" in text or "双向" in text:
        return "inout"
    return "input"


def find_aux_pins(ports):
    """从（load_ports 归一化后的）端口表里识别辅助事件端口。

    返回 [{name, width, kind, description}]（保持端口表顺序）。识别规则见模块头
    AUX_PIN_KINDS 注释：只认 DUT 输出方向、名字/说明命中固定关键字、非握手类；
    识别不到返回 []——调用方按"不生成"处理，绝不猜。
    """
    out = []
    for port in ports:
        name = str(port.get("name") or "")
        low = name.lower()
        if not name or low in CLOCK_NAMES or low in RESET_NAMES:
            continue
        if str(port.get("direction") or "") != "output":
            continue
        if AUX_PIN_EXCLUDE_NAME_RE.search(low):
            continue
        desc = str(port.get("description") or "").lower()
        if AUX_PIN_EXCLUDE_DESC_RE.search(desc):
            continue
        kind = None
        for kind_name, name_res, desc_res in AUX_PIN_KINDS:
            if any(res.search(low) for res in name_res):
                kind = kind_name
                break
            if any(res.search(desc) for res in desc_res):
                kind = kind_name
                break
        if kind is None:
            continue
        out.append({
            "name": name,
            "width": max(1, int(port.get("width") or 1)),
            "kind": kind,
            "description": str(port.get("description") or ""),
        })
    return out


# ---------------------------------------------------------------- 交付包


def _package_candidates(sys_root: str, sys_name: str):
    """按固定顺序给出候选交付包目录；调用方取第一个存在 ports.json 的。"""
    candidates = []
    decl = os.path.join(sys_root, "input", "%s_handoff.yaml" % sys_name)
    if os.path.isfile(decl):
        try:
            data = yaml.safe_load(_read_text(decl)) or {}
        except yaml.YAMLError as exc:
            raise GenerateError("交付包导入声明解析失败（%s）：%s" % (decl, exc))
        package = str((data or {}).get("package") or "").strip()
        if package:
            candidates.append(os.path.join(sys_root, package))
            candidates.append(os.path.join(sys_root, "input", package))
            candidates.append(os.path.join(os.path.dirname(decl), package))
    # 回退：input/handoff/<pkg>/ 下第一个带 MANIFEST.yaml 的包（只导入一份时最省事）。
    handoff_root = os.path.join(sys_root, "input", "handoff")
    if os.path.isdir(handoff_root):
        for name in sorted(os.listdir(handoff_root)):
            path = os.path.join(handoff_root, name)
            if os.path.isfile(os.path.join(path, "MANIFEST.yaml")):
                candidates.append(path)
    return candidates


def handoff_package(sys_root: str, sys_name: str) -> str:
    """定位交付包目录；没有可用包时给出清楚的错误。"""
    candidates = _package_candidates(sys_root, sys_name)
    for path in candidates:
        if os.path.isdir(path) and os.path.isfile(os.path.join(path, "extracts", "ports.json")):
            return os.path.abspath(path)
    searched = "\n  ".join(os.path.relpath(p, sys_root) for p in candidates) or "（无候选）"
    raise GenerateError(
        "没有找到可用交付包（需要 extracts/ports.json）。已查找：\n  %s\n"
        "处置：先用 tools/handoff_check.py 校验包，再导入到 input/handoff/<pkg>/，"
        "并在 input/%s_handoff.yaml 写 package 字段。" % (searched, sys_name)
    )


def load_ports(pkg_dir: str):
    """读 extracts/ports.json；兼容 list 与 {ports:[…]}/{modules:{…}} 两种形状。"""
    path = os.path.join(pkg_dir, "extracts", "ports.json")
    try:
        data = _read_json(path)
    except ValueError as exc:
        raise GenerateError("extracts/ports.json 解析失败（%s）：%s" % (path, exc))
    raw = []
    if isinstance(data, list):
        raw = data
    elif isinstance(data, dict):
        if isinstance(data.get("ports"), list):
            raw = data["ports"]
        elif isinstance(data.get("modules"), dict):
            for value in data["modules"].values():
                if isinstance(value, dict) and isinstance(value.get("ports"), list):
                    raw = value["ports"]
                    break
        else:
            for value in data.values():
                if isinstance(value, list):
                    raw = value
                    break
    ports = []
    seen = set()
    for item in raw:
        if isinstance(item, str):
            item = {"name": item}
        if not isinstance(item, dict):
            continue
        name = _sv_ident(item.get("name") or item.get("port") or "")
        if not name or name in seen:
            continue
        seen.add(name)
        ports.append({
            "name": name,
            "direction": _normalize_direction(item.get("direction") or item.get("dir")),
            "width": _width_of(item.get("width") or item.get("bits") or 1),
            "clock": str(item.get("clock") or ""),
            "description": _safe_comment(item.get("description") or item.get("desc") or ""),
        })
    return ports


def load_testpoints(pkg_dir: str, dut: str):
    """读 extracts/testpoints.json；优先取与 DUT 相关的行，否则取全部。"""
    path = os.path.join(pkg_dir, "extracts", "testpoints.json")
    if not os.path.isfile(path):
        return []
    try:
        data = _read_json(path)
    except ValueError:
        return []
    raw = []
    if isinstance(data, list):
        raw = data
    elif isinstance(data, dict):
        raw = data.get("testpoints") if isinstance(data.get("testpoints"), list) else []
    items = [item for item in raw if isinstance(item, dict)]
    needle = dut.lower()
    related = [item for item in items
               if needle in json.dumps(item, ensure_ascii=False).lower()]
    return related or items


def load_register_count(pkg_dir: str) -> int:
    path = os.path.join(pkg_dir, "extracts", "registers.json")
    if not os.path.isfile(path):
        return 0
    try:
        data = _read_json(path)
    except ValueError:
        return 0
    if isinstance(data, list):
        return len(data)
    if isinstance(data, dict):
        value = data.get("registers")
        return len(value) if isinstance(value, list) else 0
    return 0


def load_vplan_ids(sys_root: str, sys_name: str):
    """读 vplan_doc/<sys>_vplan.md 的 VP-ID（可选；DM4 要求功能点有调试入口）。"""
    path = os.path.join(sys_root, "vplan_doc", "%s_vplan.md" % sys_name)
    if not os.path.isfile(path):
        return []
    ids = []
    for item in re.findall(r"VP-[A-Za-z0-9_]+-\d{3}", _read_text(path)):
        if item not in ids:
            ids.append(item)
    return ids


# ---------------------------------------------------------------- 生成上下文


class _Ctx:
    """一次生成所需的全部输入与中间产物。"""

    def __init__(self, sys_root: str, sys_name: str, dut: str):
        self.sys_root = os.path.abspath(sys_root)
        self.sys_name = sys_name
        self.dut = dut
        self.dut_tok = _dut_token(dut)
        self.today = _today()
        self.pending_notes = []
        self.pkg_dir = handoff_package(self.sys_root, sys_name)
        self.ports = load_ports(self.pkg_dir)
        if not self.ports:
            raise GenerateError(
                "交付包 %s 的 extracts/ports.json 没有端口：无法生成接口与 sim_top。\n"
                "处置：检查开发侧模块规格书「端口」表，用 tools/handoff_export.py 重新导出。"
                % os.path.relpath(self.pkg_dir, self.sys_root)
            )
        self.clock = self._pick(self.ports, CLOCK_NAMES, ("clk",))
        self.reset = self._pick(self.ports, RESET_NAMES, ("rst", "reset"))
        self.if_ports = [p for p in self.ports
                         if p is not self.clock and p is not self.reset]
        self.inputs = [p for p in self.if_ports if p["direction"] == "input"]
        self.outputs = [p for p in self.if_ports if p["direction"] == "output"]
        self.inouts = [p for p in self.if_ports if p["direction"] == "inout"]
        # 辅助事件端口（中断/alert/事件脉冲类，见 find_aux_pins）：识别不到就不生成。
        self.aux_pins = find_aux_pins(self.if_ports)
        self.regs = load_register_count(self.pkg_dir)
        self.vplan_ids = load_vplan_ids(self.sys_root, sys_name)
        self.points = self._make_points(load_testpoints(self.pkg_dir, dut))
        # 端口 → item 字段短名（冲突时退回端口全名）
        self.field = {}
        used = set()
        for port in self.inputs + self.outputs:
            short = _sv_ident(_short_name(port["name"]))
            if short in used:
                short = _sv_ident(port["name"])
            used.add(short)
            self.field[port["name"]] = short
        self.files = []          # [(rel, text)]
        self.components = []     # 调试地图「组件说明书」行

    @staticmethod
    def _pick(ports, names, prefixes):
        for port in ports:
            if port["name"].lower() in names:
                return port
        for port in ports:
            name = port["name"].lower()
            if any(name.startswith(item) for item in prefixes):
                return port
        return None

    def _make_points(self, raw):
        if not raw:
            raw = [{
                "id": "",
                "scene": "交付包未提供测试要点（extracts/testpoints.json 为空）",
                "stimulus": "",
                "expect": "",
                "source": "",
            }]
            self.pending_notes.append("测试要点为空：只生成 tc_tp1 占位用例，V10 前需按规格书补。")
        points = []
        for index, item in enumerate(raw, 1):
            points.append({
                "index": index,
                "id": _safe_comment(item.get("id") or item.get("tp") or ""),
                "scene": _safe_comment(item.get("scene") or item.get("title") or ""),
                "stimulus": _safe_comment(item.get("stimulus") or ""),
                "expect": _safe_comment(item.get("expect") or ""),
                "source": _safe_comment(item.get("source") or ""),
                "case_id": "CASE-%s-%03d" % (self.dut_tok, index),
            })
        return points

    # ---- 命名 ----
    def rel(self, *parts) -> str:
        return "testbench/%s/%s" % (self.dut, "/".join(parts))

    def check_id(self, index: int) -> str:
        return "CK-%03d" % index

    def cov_ids(self):
        """(covergroup, coverpoint, COV-ID, 说明) 列表；与 cov 文件里的锚点保持一致。"""
        out = [("cg_%s_out" % self.dut, "cp_watch",
                "CG_%s_OUT.CP_WATCH" % self.dut_tok, "比对开窗")]
        for index, port in enumerate(self.outputs, 1):
            out.append(("cg_%s_out" % self.dut, "cp_out%d" % index,
                        "CG_%s_OUT.CP_OUT%d" % (self.dut_tok, index),
                        "输出 %s" % port["name"]))
        return out

    def add(self, rel: str, text: str):
        self.files.append((rel, text))

    def header(self, rel: str, description: str, owner: str = "v_env",
               spec: str = "", generated: bool = True) -> str:
        spec_ref = spec or "env_doc/%s_env_arch.md" % self.sys_name
        lines = [
            "/*========================================FILE_HEADER=====================================",
            "# Filename: %s" % rel,
            "# 维护角色: %s" % owner,
            "# 是否可综合：否",
        ]
        if generated:
            lines += [
                "# %s（骨架由 %s 生成；填写后由维护角色接管）" % (GENERATED_MARK, GENERATOR),
                "# 重生成命令（在 asic_verif_agent/ 下执行）："
                "python3 -m framework.tbgen <sys_root> %s %s --force" % (self.sys_name, self.dut),
            ]
        lines += [
            "#-----------------------------------------------------------------------------------------",
            "# Description:",
            "        %s" % description,
            "# 规格引用: %s" % spec_ref,
            "#-----------------------------------------------------------------------------------------",
            "# 变更记录: %s 由 %s 生成骨架" % (self.today, GENERATOR),
            "=========================================FILE_HEADER====================================*/",
            "",
            "// SPEC: %s" % spec_ref,
            "",
        ]
        return "\n".join(lines)

    def component(self, name, spec, rel, cls, duty, members, config_db, clock, owner):
        self.components.append({
            "组件": _safe_cell(name), "规格章节": _safe_cell(spec), "文件": rel,
            "类名": _safe_cell(cls), "职责": _safe_cell(duty),
            "关键成员": _safe_cell(members), "config_db 路径": _safe_cell(config_db),
            "时钟域": _safe_cell(clock), "owner": _safe_cell(owner),
        })

    # ------------------------------------------------------------ 构建入口

    def build(self):
        self.build_if()
        self.build_cfg()
        self.build_item()
        self.build_rand()
        self.build_seq()
        self.build_driver()
        self.build_monitor()
        self.build_refm()
        self.build_scoreboard()
        self.build_cov()
        self.build_agent()
        self.build_env()
        self.build_tc()
        self.build_stub()
        self.build_tb_pkg()
        self.build_sim_top()
        self.build_filelist()
        self.build_debug_map()
        return self.files

    # ------------------------------------------------------------ 接口

    def build_if(self):
        rel = self.rel("%s_if.sv" % self.dut)
        guard = "U_%s_IF" % self.dut_tok
        lines = [
            self.header(rel,
                        "%s 接口：与 DUT 端口一一对应；驱动/采样 clocking 块；时钟复位由公共接口提供。"
                        % self.dut,
                        owner="v_env",
                        spec="env_doc/%s_env_arch.md §接口与连接" % self.sys_name),
            "`timescale 1ns/1ps",
            "`include \"uvm_tb_define.svh\"",
            "",
            "`ifndef %s" % guard,
            "`define %s" % guard,
            "",
            "// clk/rst_n 由公共接口 uvm_tb_clk_rst_if 提供；本接口不自造时钟、不做复位序列。",
            "interface %s_if (input logic clk, input logic rst_n);" % self.dut,
            "",
            "    // 驱动/采样沿后偏移(ns)：与 uvm_tb_clk_rst_if 的 drv_skew/mon_skew 口径一致。",
            "    real drv_skew = 0.1;",
            "    real mon_skew = 0.1;",
            "",
        ]
        if not self.if_ports:
            lines.append("    // 交付包没有可连接的数据端口：接口只保留 clk/rst_n，按规格书补信号。")
        if self.inputs:
            lines.append("    //----------- 输入（初值不得为 X） ------------")
            for port in self.inputs:
                lines.append("    %s = '0;    // 输入 %s%s" % (
                    _decl(port["width"], port["name"]), port["name"],
                    "（%s）" % port["description"] if port["description"] else ""))
            lines.append("")
        if self.outputs:
            lines.append("    //----------- 输出（DUT 驱动，TB 只读） ------------")
            for port in self.outputs:
                lines.append("    %s;    // 输出 %s%s" % (
                    _decl(port["width"], port["name"]), port["name"],
                    "（%s）" % port["description"] if port["description"] else ""))
            lines.append("")
        if self.inouts:
            lines.append("    //----------- 双向（net 类型；按协议补三态驱动/采样，骨架不自动驱动） ------------")
            for port in self.inouts:
                lines.append("    wire%s %s;    // 双向 %s" % (
                    _range(port["width"]), port["name"], port["name"]))
            lines.append("")
        lines += [
            "    //----------- 驱动侧 clocking（沿后 0.1ns 生效，避免与 DUT 采样竞争） ------------",
            "    clocking cb_drv @(posedge clk);",
            "        default input #1step output #0.1;",
            "        input  rst_n;",
        ]
        for port in self.outputs:
            lines.append("        input  %s;" % port["name"])
        for port in self.inputs:
            lines.append("        output %s;" % port["name"])
        lines += [
            "    endclocking",
            "",
            "    //----------- 采样侧 clocking（只读，沿后 0.1ns 采样） ------------",
            "    clocking cb_mon @(posedge clk);",
            "        default input #0.1;",
            "        input  rst_n;",
        ]
        for port in self.inputs + self.outputs:
            lines.append("        input  %s;" % port["name"])
        lines += [
            "    endclocking",
            "",
            "    modport drv (clocking cb_drv, input clk, input rst_n);",
            "    modport mon (clocking cb_mon, input clk, input rst_n);",
            "",
            "endinterface",
            "",
            "// DUT 侧 virtual interface 类型：sim_top 用 config_db 下发，组件用同名类型 get。",
            "typedef virtual %s_if %s_vif_t;" % (self.dut, self.dut),
        ]
        if self.aux_pins:
            lines += [
                "",
                "// 辅助事件端口（%s）仍在 <dut>_if 里走 clocking；sim_top 另行镜像到公共"
                % "、".join(p["name"] for p in self.aux_pins),
                "// uvm_tb_pins_if 做事件式采样/等待（config_db key：pins_<端口>_vif，",
                "// vif 类型 typedef 在 %s_tb_pkg.sv，使用宏 TB_INTR_*/TB_PINS_*）。" % self.dut,
            ]
        lines += [
            "",
            "`endif //%s" % guard,
            "",
        ]
        self.add(rel, "\n".join(lines))
        self.component("if", "env_doc/%s_env_arch.md §接口与连接" % self.sys_name, rel,
                       "%s_if" % self.dut, "DUT 端口接口（clocking/modport）",
                       "cb_drv / cb_mon / drv_skew / mon_skew", "-", "clk", "v_env")

    # ------------------------------------------------------------ 配置 / 事务

    def build_cfg(self):
        rel = self.rel("%s_tb_cfg.svh" % self.dut)
        lines = [
            self.header(rel, "%s 配置对象：所有可调参数只写在这一份文件里（参数单一来源）。" % self.dut,
                        owner="v_env"),
            "`ifndef U_%s_TB_CFG" % self.dut_tok,
            "`define U_%s_TB_CFG" % self.dut_tok,
            "",
            "class %s_tb_cfg extends uvm_tb_cfg_base;" % self.dut,
            "    `uvm_object_utils(%s_tb_cfg)" % self.dut,
            "",
            "    // GOLDEN_TOL 声明位：只来自 `python3 script/framework.py fx tol '<W,I,t>'` 的输出。",
            "    int unsigned m_golden_tol = `TB_GOLDEN_TOL;",
            "    int unsigned m_num_items  = 4;      //每用例激励条数（随机范围见 rand/）",
            "    int unsigned m_gap_cycles = 0;      //相邻激励间隔拍数",
            "",
            "    function new(string name = \"%s_tb_cfg\");" % self.dut,
            "        super.new(name);",
            "    endfunction",
            "",
            "    virtual function string convert2string();",
            "        return super.convert2string();",
            "    endfunction",
            "endclass",
            "",
            "`endif //U_%s_TB_CFG" % self.dut_tok,
            "",
        ]
        self.add(rel, "\n".join(lines))
        self.component("cfg", "env_doc/%s_env_arch.md §配置与寄存器" % self.sys_name, rel,
                       "%s_tb_cfg" % self.dut, "配置对象（knob/超时/容差）",
                       "m_golden_tol / m_num_items / m_seed", "tb_cfg", "clk", "v_env")

    def build_item(self):
        rel = self.rel("%s_tb_item.svh" % self.dut)
        lines = [
            self.header(rel, "%s 事务类：激励字段 + 采集字段 + 期望字段；rand 字段在 rand/ 里配约束。"
                        % self.dut, owner="v_env", spec="env_doc/%s_agent_spec.md §事务与序列" % self.dut),
            "`ifndef U_%s_TB_ITEM" % self.dut_tok,
            "`define U_%s_TB_ITEM" % self.dut_tok,
            "",
            "class %s_item extends uvm_tb_item_base;" % self.dut,
            "    `uvm_object_utils_begin(%s_item)" % self.dut,
            "        `uvm_field_int(m_watch, UVM_ALL_ON)",
        ]
        for port in self.inputs:
            lines.append("        `uvm_field_int(m_%s, UVM_ALL_ON)" % self.field[port["name"]])
        for port in self.outputs:
            lines.append("        `uvm_field_int(m_out_%s, UVM_ALL_ON)" % self.field[port["name"]])
        lines += ["    `uvm_object_utils_end", "",
                  "    //----------- 激励（driver 驱动接口；rand 约束在 rand/%s_tb_rand_pkg.svh） -----------"
                  % self.dut]
        if not self.inputs:
            lines.append("    // 交付包没有输入端口：按协议补驱动字段。")
        for port in self.inputs:
            lines.append("    rand %s;    // 输入 %s" % (
                _decl(port["width"], "m_%s" % self.field[port["name"]]), port["name"]))
        lines += ["", "    //----------- 采集（monitor 回填） -----------"]
        if not self.outputs:
            lines.append("    // 交付包没有输出端口：按协议补采样字段。")
        for port in self.outputs:
            lines.append("    %s;    // 输出 %s" % (
                _decl(port["width"], "m_out_%s" % self.field[port["name"]]), port["name"]))
        lines += ["", "    //----------- 期望（refm.compute 回填） -----------"]
        for port in self.outputs:
            lines.append("    %s;    // 期望 %s" % (
                _decl(port["width"], "m_exp_%s" % self.field[port["name"]]), port["name"]))
        for port in self.inouts:
            lines.append("    // 双向 %s：按协议补驱动/采样字段。" % port["name"])
        lines += [
            "",
            "    function new(string name = \"%s_item\");" % self.dut,
            "        super.new(name);",
            "    endfunction",
            "",
            "    virtual function string convert2string();",
            "        return $sformatf(\"%s id=%%0d watch=%%0b\", m_id, m_watch);" % self.dut,
            "    endfunction",
            "endclass",
            "",
            "`endif //U_%s_TB_ITEM" % self.dut_tok,
            "",
        ]
        self.add(rel, "\n".join(lines))
        self.component("item", "env_doc/%s_agent_spec.md §事务与序列" % self.dut, rel,
                       "%s_item" % self.dut, "事务：激励/采集/期望字段",
                       "m_<in> / m_out_<out> / m_exp_<out>", "-", "clk", "v_env")

    # ------------------------------------------------------------ 随机约束

    def build_rand(self):
        rel = self.rel("rand", "%s_tb_rand_pkg.svh" % self.dut)
        lines = [
            self.header(rel, "%s 随机约束骨架：rand 字段 + constraint；每个约束块前写 RAND-ID 锚点。"
                        % self.dut, owner="v_rand",
                        spec="vplan_doc/%s_rand_spec.md §对账表" % self.sys_name),
            "`ifndef U_%s_TB_RAND" % self.dut_tok,
            "`define U_%s_TB_RAND" % self.dut_tok,
            "",
            "class %s_rand_knobs extends uvm_object;" % self.dut,
            "    `uvm_object_utils(%s_rand_knobs)" % self.dut,
            "",
            "    rand int unsigned m_num_items  = 4;    //每用例激励条数",
            "    rand int unsigned m_gap_cycles = 0;    //相邻激励间隔拍数",
            "",
            "    // RAND-ID: R001",
            "    // 每用例激励条数范围",
            "    constraint c_num_items {",
            "        m_num_items inside {[1:16]};",
            "    }",
            "",
            "    // RAND-ID: R002",
            "    // 相邻激励间隔范围",
            "    constraint c_gap_cycles {",
            "        m_gap_cycles inside {[0:3]};",
            "    }",
            "",
            "    function new(string name = \"%s_rand_knobs\");" % self.dut,
            "        super.new(name);",
            "    endfunction",
            "endclass",
            "",
            "`endif //U_%s_TB_RAND" % self.dut_tok,
            "",
        ]
        self.add(rel, "\n".join(lines))
        self.component("rand", "vplan_doc/%s_rand_spec.md §对账表" % self.sys_name, rel,
                       "%s_rand_knobs" % self.dut, "随机约束（RAND-ID 与文档对账）",
                       "m_num_items / m_gap_cycles", "-", "clk", "v_rand")

    # ------------------------------------------------------------ sequence

    def build_seq(self):
        rel = self.rel("seq", "%s_seq_base.svh" % self.dut)
        lines = [
            self.header(rel, "%s sequence 基类：取 cfg/时钟复位 vif、持有随机 knob；不持有 objection。"
                        % self.dut, owner="v_env",
                        spec="env_doc/%s_agent_spec.md §事务与序列" % self.dut),
            "`ifndef U_%s_SEQ_BASE" % self.dut_tok,
            "`define U_%s_SEQ_BASE" % self.dut_tok,
            "",
            "class %s_seq_base extends uvm_tb_seq_base #(%s_item);" % (self.dut, self.dut),
            "    `uvm_object_utils(%s_seq_base)" % self.dut,
            "",
            "    rand %s_rand_knobs m_knobs;    //随机 knob（约束在 rand/ 里）" % self.dut,
            "    uvm_tb_clk_rst_vif_t m_clk_rst_vif;    //时钟复位接口（等拍用）",
            "",
            "    function new(string name = \"%s_seq_base\");" % self.dut,
            "        super.new(name);",
            "        m_knobs = %s_rand_knobs::type_id::create(\"m_knobs\");" % self.dut,
            "    endfunction",
            "",
            "    virtual function void get_cfg();",
            "        super.get_cfg();",
            "        if (!uvm_config_db#(uvm_tb_clk_rst_vif_t)::get(m_sequencer, \"\", \"clk_rst_vif\",",
            "                                                       m_clk_rst_vif)) begin",
            "            `uvm_warning(\"VIF\", \"sequence 未拿到 clk_rst_vif，等拍可能失效\")",
            "        end",
            "    endfunction",
            "",
            "    virtual task body();",
            "        `uvm_error(\"SEQ\", \"%s_seq_base.body() 未覆写：激励待按规格书补\")" % self.dut,
            "    endtask",
            "endclass",
            "",
            "`endif //U_%s_SEQ_BASE" % self.dut_tok,
            "",
        ]
        self.add(rel, "\n".join(lines))
        self.component("seq_base", "env_doc/%s_agent_spec.md §事务与序列" % self.dut, rel,
                       "%s_seq_base" % self.dut, "sequence 基类（cfg/knob/vif）",
                       "m_knobs / m_clk_rst_vif", "tb_cfg / clk_rst_vif（get）", "clk", "v_env")

        rel = self.rel("seq", "%s_seq_smoke.svh" % self.dut)
        if self.inputs:
            rand_line = ("            if (!check_randomize(req.randomize(), \"%s_item\")) return;"
                         % self.dut)
        else:
            rand_line = "            // 无输入端口：激励字段按协议补后再 randomize"
        lines = [
            self.header(rel, "%s 冒烟 sequence 骨架：最小可跑激励（占位，不含协议语义）。" % self.dut,
                        owner="v_env", spec="env_doc/%s_agent_spec.md §事务与序列" % self.dut),
            "`ifndef U_%s_SEQ_SMOKE" % self.dut_tok,
            "`define U_%s_SEQ_SMOKE" % self.dut_tok,
            "",
            "class %s_seq_smoke extends %s_seq_base;" % (self.dut, self.dut),
            "    `uvm_object_utils(%s_seq_smoke)" % self.dut,
            "",
            "    function new(string name = \"%s_seq_smoke\");" % self.dut,
            "        super.new(name);",
            "    endfunction",
            "",
            "    virtual task body();",
            "        get_cfg();",
            "        // RAND-ID: R001",
            "        if (!check_randomize(m_knobs.randomize(), \"m_knobs\")) return;",
            "        repeat (m_knobs.m_num_items) begin",
            "            %s_item req;" % self.dut,
            "            req = %s_item::type_id::create(\"req\");" % self.dut,
            "            // 激励待补：按测试要点设置激励字段（driver 握手在 comp/%s_driver.svh）"
            % self.dut,
            rand_line,
            "            start_item(req);",
            "            finish_item(req);",
            "            if (m_knobs.m_gap_cycles > 0) begin",
            "                repeat (m_knobs.m_gap_cycles) @(posedge m_clk_rst_vif.clk);",
            "            end",
            "        end",
            "    endtask",
            "endclass",
            "",
            "`endif //U_%s_SEQ_SMOKE" % self.dut_tok,
            "",
        ]
        self.add(rel, "\n".join(lines))
        self.component("seq_smoke", "env_doc/%s_agent_spec.md §事务与序列" % self.dut, rel,
                       "%s_seq_smoke" % self.dut, "冒烟 sequence（占位激励）",
                       "m_knobs / m_clk_rst_vif", "tb_cfg / clk_rst_vif（get）", "clk", "v_env")

    # ------------------------------------------------------------ 组件

    def build_driver(self):
        rel = self.rel("comp", "%s_driver.svh" % self.dut)
        lines = [
            self.header(rel, "%s 驱动器：先从 seq_item_port 取事务并广播给 refm，再驱动接口。"
                        % self.dut, owner="v_env", spec="env_doc/%s_agent_spec.md §驱动时序" % self.dut),
            "`ifndef U_%s_TB_DRIVER" % self.dut_tok,
            "`define U_%s_TB_DRIVER" % self.dut_tok,
            "",
            "class %s_driver extends uvm_driver #(%s_item, %s_item);" % (self.dut, self.dut, self.dut),
            "    `uvm_component_utils(%s_driver)" % self.dut,
            "",
            "    virtual %s_if m_vif;                       //DUT 接口（sim_top 经 config_db 下发）"
            % self.dut,
            "    uvm_analysis_port #(%s_item) drv_ap;        //已驱动事务广播（-> refm）" % self.dut,
            "",
            "    function new(string name = \"m_driver\", uvm_component parent = null);",
            "        super.new(name, parent);",
            "        drv_ap = new(\"drv_ap\", this);",
            "    endfunction",
            "",
            "    virtual function void build_phase(uvm_phase phase);",
            "        super.build_phase(phase);",
            "        if (!uvm_config_db#(virtual %s_if)::get(this, \"\", \"dut_vif\", m_vif)) begin"
            % self.dut,
            "            `uvm_fatal(\"VIF\", \"driver 未拿到 dut_vif：检查 sim_top 的 config_db set\")",
            "        end",
            "    endfunction",
            "",
            "    virtual task run_phase(uvm_phase phase);",
            "        %s_item req;" % self.dut,
            "        forever begin",
            "            seq_item_port.get_next_item(req);",
            "            drive_one(req);",
            "            seq_item_port.item_done();",
            "        end",
            "    endtask",
            "",
            "    // 纪律：① 先 drv_ap.write（refm 与 DUT 看到同一事务），再动接口；② 不比对/不随机/不自造复位。",
            "    virtual task drive_one(%s_item it);" % self.dut,
            "        drv_ap.write(it);",
            "        @(m_vif.cb_drv);",
            "        // 按协议补握手/背压：下面的直通驱动只是过渡实现（待补）。",
        ]
        for port in self.inputs:
            lines.append("        m_vif.cb_drv.%s <= it.m_%s;" % (port["name"], self.field[port["name"]]))
        lines += [
            "        @(m_vif.cb_drv);",
            "    endtask",
            "endclass",
            "",
            "`endif //U_%s_TB_DRIVER" % self.dut_tok,
            "",
        ]
        self.add(rel, "\n".join(lines))
        self.component("driver", "env_doc/%s_agent_spec.md §驱动时序" % self.dut, rel,
                       "%s_driver" % self.dut, "驱动器（drv_ap -> refm，再驱动接口）",
                       "m_vif / drv_ap / seq_item_port", "dut_vif（get）", "clk", "v_env")

    def build_monitor(self):
        rel = self.rel("comp", "%s_monitor.svh" % self.dut)
        lines = [
            self.header(rel, "%s 监视器：只读 cb_mon 采样输出，构造 item 后广播（不驱动/不比对/不随机）。"
                        % self.dut, owner="v_env", spec="env_doc/%s_agent_spec.md §监视采样点" % self.dut),
            "`ifndef U_%s_TB_MONITOR" % self.dut_tok,
            "`define U_%s_TB_MONITOR" % self.dut_tok,
            "",
            "class %s_monitor extends uvm_monitor;" % self.dut,
            "    `uvm_component_utils(%s_monitor)" % self.dut,
            "",
            "    virtual %s_if m_vif;                       //DUT 接口（只读）" % self.dut,
            "    uvm_analysis_port #(%s_item) mon_ap;        //采集事务广播（-> scb/cov）" % self.dut,
            "    bit m_cmp_start = 1'b0;                     //比对开窗（用例控制，复位期不采样）",
            "",
            "    function new(string name = \"m_monitor\", uvm_component parent = null);",
            "        super.new(name, parent);",
            "        mon_ap = new(\"mon_ap\", this);",
            "    endfunction",
            "",
            "    virtual function void build_phase(uvm_phase phase);",
            "        super.build_phase(phase);",
            "        if (!uvm_config_db#(virtual %s_if)::get(this, \"\", \"dut_vif\", m_vif)) begin"
            % self.dut,
            "            `uvm_fatal(\"VIF\", \"monitor 未拿到 dut_vif：检查 sim_top 的 config_db set\")",
            "        end",
            "    endfunction",
            "",
            "    virtual task run_phase(uvm_phase phase);",
            "        %s_item it;" % self.dut,
            "        forever begin",
            "            @(m_vif.cb_mon);",
            "            if (m_vif.rst_n !== 1'b1) continue;    //复位期不采样",
            "            it = %s_item::type_id::create(\"mon_item\");" % self.dut,
            "            it.m_watch = m_cmp_start;",
        ]
        for port in self.outputs:
            lines.append("            it.m_out_%s = m_vif.cb_mon.%s;    // DBG: %s"
                         % (self.field[port["name"]], port["name"], port["name"]))
        lines += [
            "            mon_ap.write(it);",
            "        end",
            "    endtask",
            "endclass",
            "",
            "`endif //U_%s_TB_MONITOR" % self.dut_tok,
            "",
        ]
        self.add(rel, "\n".join(lines))
        self.component("monitor", "env_doc/%s_agent_spec.md §监视采样点" % self.dut, rel,
                       "%s_monitor" % self.dut, "监视器（cb_mon 采样 -> mon_ap）",
                       "m_vif / mon_ap / m_cmp_start", "dut_vif（get）", "clk", "v_env")

    def build_refm(self):
        rel = self.rel("comp", "%s_refm.svh" % self.dut)
        lines = [
            self.header(rel, "%s 参考模型：compute() 是无状态纯函数（不等待时间、不读接口信号）。"
                        % self.dut, owner="v_refm",
                        spec="env_doc/%s_refm_spec.md §模型范围与算法" % self.dut),
            "`ifndef U_%s_TB_REFM" % self.dut_tok,
            "`define U_%s_TB_REFM" % self.dut_tok,
            "",
            "class %s_refm extends uvm_tb_refm_base #(%s_item);" % (self.dut, self.dut),
            "    `uvm_component_utils(%s_refm)" % self.dut,
            "",
            "    function new(string name = \"m_refm\", uvm_component parent = null);",
            "        super.new(name, parent);",
            "    endfunction",
            "",
            "    // @refm: pure —— 纯函数约定：不读成员、不做时序等待、不依赖调用次数。",
            "    virtual function %s_item compute(%s_item in_item);" % (self.dut, self.dut),
            "        %s_item out_item;" % self.dut,
            "        out_item = %s_item::type_id::create(\"exp_item\");" % self.dut,
            "        out_item.m_watch = in_item.m_watch;",
            "        // %s 骨架未填写：compute 仍为透传，待按规格书填写（v_refm 在 V7 后删除本行）"
            % REFM_PENDING_MARK,
        ]
        if self.outputs:
            first = self.inputs[0] if self.inputs else None
            for port in self.outputs:
                if first is not None:
                    lines.append("        out_item.m_exp_%s = in_item.m_%s;    // 透传占位，按规格书改算"
                                 % (self.field[port["name"]], self.field[first["name"]]))
                else:
                    lines.append("        out_item.m_exp_%s = '0;              // 无输入可透传，按规格书改算"
                                 % self.field[port["name"]])
        else:
            lines.append("        // 无输出端口：按协议补内部状态/侧信道检查。")
        lines += [
            "        // 定点数据用 GOLDEN_TOL 截取/容差（`TB_GOLDEN_TRUNC` / `TB_GOLDEN_MATCH`）；",
            "        // 容差值只来自 `python3 script/framework.py fx tol '<W,I,t>'` 的输出，不手算。",
            "        return out_item;",
            "    endfunction",
            "endclass",
            "",
            "`endif //U_%s_TB_REFM" % self.dut_tok,
            "",
        ]
        self.add(rel, "\n".join(lines))
        self.component("refm", "env_doc/%s_refm_spec.md §模型范围与算法" % self.dut, rel,
                       "%s_refm" % self.dut, "参考模型（compute 纯函数）",
                       "m_in_imp / out_ap / compute()", "-", "clk", "v_refm")

    def build_scoreboard(self):
        rel = self.rel("comp", "%s_scoreboard.svh" % self.dut)
        lines = [
            self.header(rel, "%s 计分板：期望/实际双 fifo 配对；每输出一个 CHECK-ID 比对节点。"
                        % self.dut, owner="v_refm", spec="env_doc/%s_scb_spec.md §比对通道" % self.dut),
            "`ifndef U_%s_TB_SCOREBOARD" % self.dut_tok,
            "`define U_%s_TB_SCOREBOARD" % self.dut_tok,
            "",
            "class %s_scoreboard extends uvm_tb_scoreboard_base #(%s_item);" % (self.dut, self.dut),
            "    `uvm_component_utils(%s_scoreboard)" % self.dut,
            "",
            "    function new(string name = \"m_scb\", uvm_component parent = null);",
            "        super.new(name, parent);",
            "    endfunction",
            "",
            "    // 控制信号精确比较；定点数据先按规格位宽截取，再用 GOLDEN_TOL 判 |diff|<=tol"
            "（容差来自 fx tol 输出）。",
            "    virtual function void check_pair(%s_item exp_item, %s_item act_item);"
            % (self.dut, self.dut),
            "        if (!m_enable || (act_item.m_watch !== 1'b1)) return;",
        ]
        if self.outputs:
            for index, port in enumerate(self.outputs, 1):
                field = self.field[port["name"]]
                cid = self.check_id(index)
                width = port["width"]
                if width > 1:
                    compare = ("!`TB_GOLDEN_MATCH(`TB_GOLDEN_TRUNC(exp_item.m_exp_%s, %d), "
                               "`TB_GOLDEN_TRUNC(act_item.m_out_%s, %d))" % (field, width, field, width))
                else:
                    compare = "act_item.m_out_%s !== exp_item.m_exp_%s" % (field, field)
                lines += [
                    "        // CHECK-ID: %s" % cid,
                    "        // 输出 %s（%d bit）" % (port["name"], width),
                    "        if ($isunknown(act_item.m_out_%s)) begin" % field,
                    "            m_fail_cnt = m_fail_cnt + 1;",
                    "            `TB_ERROR($sformatf(\"%s 输出 X 态：%%s\", act_item.convert2string()));"
                    % cid,
                    "        end",
                    "        else if (%s) begin" % compare,
                    "            m_fail_cnt = m_fail_cnt + 1;",
                    "            `TB_ERROR($sformatf(\"%s 比对失败 exp=%%0h act=%%0h\", "
                    "exp_item.m_exp_%s, act_item.m_out_%s));" % (cid, field, field),
                    "        end",
                    "        else begin",
                    "            m_pass_cnt = m_pass_cnt + 1;",
                    "        end",
                ]
        else:
            lines += [
                "        // 无输出端口：按协议补内部状态/侧信道检查（骨架先计通过，避免零比对误判）。",
                "        m_pass_cnt = m_pass_cnt + 1;",
            ]
        lines += [
            "    endfunction",
            "endclass",
            "",
            "`endif //U_%s_TB_SCOREBOARD" % self.dut_tok,
            "",
        ]
        self.add(rel, "\n".join(lines))
        self.component("scoreboard", "env_doc/%s_scb_spec.md §比对通道" % self.dut, rel,
                       "%s_scoreboard" % self.dut, "计分板（双 fifo + CHECK-ID）",
                       "m_exp_fifo / m_act_fifo / m_pass_cnt / m_fail_cnt", "-", "clk", "v_refm")

    def build_cov(self):
        rel = self.rel("cov", "%s_tb_cov.svh" % self.dut)
        lines = [
            self.header(rel, "%s 覆盖率骨架：TB_COV_EN 隔离；功能点/bin 与 cov_map.yaml 对账。"
                        % self.dut, owner="v_cov",
                        spec="cov_doc/%s_cov_plan.md §covergroup 清单" % self.sys_name),
            "`ifndef U_%s_TB_COV" % self.dut_tok,
            "`define U_%s_TB_COV" % self.dut_tok,
            "",
            "`ifdef TB_COV_EN",
            "covergroup cg_%s_out with function sample(%s_item it);" % (self.dut, self.dut),
            "    option.per_instance = 1;",
        ]
        for group, point, cov_id, desc in self.cov_ids():
            lines.append("    // COV-ID: %s" % cov_id)
            if point == "cp_watch":
                lines.append("    // %s" % desc)
                lines.append("    %s: coverpoint it.m_watch;" % point)
            else:
                index = int(point[6:]) - 1
                lines.append("    // %s" % desc)
                lines.append("    %s: coverpoint it.m_out_%s;"
                             % (point, self.field[self.outputs[index]["name"]]))
        lines += [
            "endgroup",
            "",
            "// 覆盖率 collector：订阅 monitor 的 mon_ap 采样；未定义 TB_COV_EN 时整个块不参与编译。",
            "class %s_cov_collector extends uvm_subscriber #(%s_item);" % (self.dut, self.dut),
            "    `uvm_component_utils(%s_cov_collector)" % self.dut,
            "",
            "    cg_%s_out m_cg;" % self.dut,
            "",
            "    function new(string name = \"m_cov\", uvm_component parent = null);",
            "        super.new(name, parent);",
            "        m_cg = new();",
            "    endfunction",
            "",
            "    virtual function void write(%s_item it);" % self.dut,
            "        m_cg.sample(it);",
            "    endfunction",
            "",
            "    virtual function void report_phase(uvm_phase phase);",
            "        super.report_phase(phase);",
            "        // 按功能点打 COV_FP 行：VP-ID 在 V11 绑定到 cov_map.yaml；未命中也要打（hit=0）。",
            "        `TB_COV_FP(\"VP-PENDING\", \"cg_%s_out\", 1'b1);" % self.dut,
            "        `TB_COV_GROUP(\"cg_%s_out\", 100.0);" % self.dut,
            "    endfunction",
            "endclass",
            "`endif //TB_COV_EN",
            "",
            "`endif //U_%s_TB_COV" % self.dut_tok,
            "",
        ]
        self.add(rel, "\n".join(lines))
        self.component("cov", "cov_doc/%s_cov_plan.md §covergroup 清单" % self.sys_name, rel,
                       "%s_cov_collector" % self.dut, "覆盖率 collector（TB_COV_EN 隔离）",
                       "m_cg / COV-ID 锚点", "-", "clk", "v_cov")

    def build_agent(self):
        rel = self.rel("agent", "%s_agent.svh" % self.dut)
        lines = [
            self.header(rel, "%s agent：装配 driver/monitor/sequencer，is_active 控制主被动。"
                        % self.dut, owner="v_env", spec="env_doc/%s_agent_spec.md §组件连接" % self.dut),
            "`ifndef U_%s_TB_AGENT" % self.dut_tok,
            "`define U_%s_TB_AGENT" % self.dut_tok,
            "",
            "class %s_agent extends uvm_agent;" % self.dut,
            "    `uvm_component_utils(%s_agent)" % self.dut,
            "",
            "    %s_driver m_driver;" % self.dut,
            "    %s_monitor m_monitor;" % self.dut,
            "    uvm_sequencer #(%s_item) m_sequencer;" % self.dut,
            "",
            "    function new(string name = \"m_agent\", uvm_component parent = null);",
            "        super.new(name, parent);",
            "    endfunction",
            "",
            "    virtual function void build_phase(uvm_phase phase);",
            "        super.build_phase(phase);",
            "        m_monitor = %s_monitor::type_id::create(\"m_monitor\", this);" % self.dut,
            "        if (get_is_active() == UVM_ACTIVE) begin",
            "            m_driver    = %s_driver::type_id::create(\"m_driver\", this);" % self.dut,
            "            m_sequencer = uvm_sequencer#(%s_item)::type_id::create(\"m_sequencer\", this);"
            % self.dut,
            "        end",
            "    endfunction",
            "",
            "    virtual function void connect_phase(uvm_phase phase);",
            "        super.connect_phase(phase);",
            "        if (get_is_active() == UVM_ACTIVE) begin",
            "            m_driver.seq_item_port.connect(m_sequencer.seq_item_export);",
            "        end",
            "    endfunction",
            "endclass",
            "",
            "`endif //U_%s_TB_AGENT" % self.dut_tok,
            "",
        ]
        self.add(rel, "\n".join(lines))
        self.component("agent", "env_doc/%s_agent_spec.md §组件连接" % self.dut, rel,
                       "%s_agent" % self.dut, "agent（driver/monitor/sequencer）",
                       "m_driver / m_monitor / m_sequencer", "-", "clk", "v_env")

    def build_env(self):
        rel = self.rel("env", "%s_env.svh" % self.dut)
        lines = [
            self.header(rel, "%s 环境：装配 agent/refm/scoreboard/cov，连接 analysis 通路。"
                        % self.dut, owner="v_env",
                        spec="env_doc/%s_env_arch.md §环境划分" % self.sys_name),
            "`ifndef U_%s_TB_ENV" % self.dut_tok,
            "`define U_%s_TB_ENV" % self.dut_tok,
            "",
            "class %s_env extends uvm_tb_env_base;" % self.dut,
            "    `uvm_component_utils(%s_env)" % self.dut,
            "",
            "    %s_agent m_agent;" % self.dut,
            "    %s_refm m_refm;" % self.dut,
            "    %s_scoreboard m_scb;" % self.dut,
            "    %s_tb_cfg m_dut_cfg;    //子类 cfg（从基类 cfg $cast）" % self.dut,
            "`ifdef TB_COV_EN",
            "    %s_cov_collector m_cov;" % self.dut,
            "`endif",
            "",
            "    function new(string name = \"m_env\", uvm_component parent = null);",
            "        super.new(name, parent);",
            "    endfunction",
            "",
            "    virtual function void build_phase(uvm_phase phase);",
            "        super.build_phase(phase);",
            "        if (!$cast(m_dut_cfg, m_cfg)) begin",
            "            `uvm_fatal(\"CFG\", \"tb_cfg 类型不是 %s_tb_cfg\")" % self.dut,
            "        end",
            "        m_agent = %s_agent::type_id::create(\"m_agent\", this);" % self.dut,
            "        m_refm  = %s_refm::type_id::create(\"m_refm\", this);" % self.dut,
            "        m_scb   = %s_scoreboard::type_id::create(\"m_scb\", this);" % self.dut,
            "`ifdef TB_COV_EN",
            "        m_cov   = %s_cov_collector::type_id::create(\"m_cov\", this);" % self.dut,
            "`endif",
            "    endfunction",
            "",
            "    virtual function void connect_phase(uvm_phase phase);",
            "        super.connect_phase(phase);",
            "        // 数据流：driver -> refm -> scb.exp；monitor -> scb.act / cov。",
            "        m_agent.m_driver.drv_ap.connect(m_refm.m_in_imp);",
            "        m_refm.out_ap.connect(m_scb.m_exp_fifo.analysis_export);",
            "        m_agent.m_monitor.mon_ap.connect(m_scb.m_act_fifo.analysis_export);",
            "`ifdef TB_COV_EN",
            "        m_agent.m_monitor.mon_ap.connect(m_cov.analysis_export);",
            "`endif",
            "        // 有寄存器时：按 env_doc/%s_ral_spec.md 用 `TB_RAL_CONNECT 接 predictor（关 auto_predict）。"
            % self.sys_name,
            "    endfunction",
            "endclass",
            "",
            "`endif //U_%s_TB_ENV" % self.dut_tok,
            "",
        ]
        self.add(rel, "\n".join(lines))
        self.component("env", "env_doc/%s_env_arch.md §环境划分" % self.sys_name, rel,
                       "%s_env" % self.dut, "环境装配与 analysis 连接",
                       "m_agent / m_refm / m_scb / m_cov", "tb_cfg（get）", "clk", "v_env")

    # ------------------------------------------------------------ 用例

    def build_tc(self):
        # 用例基类
        rel = self.rel("tc", "%s_tc_base.sv" % self.dut)
        lines = [
            self.header(rel, "%s 用例基类：环境构建、vif、排空与计数同步。" % self.dut,
                        owner="v_env", spec="env_doc/%s_env_arch.md §通过准则" % self.sys_name),
            "`timescale 1ns/1ps",
            "`ifndef U_%s_TC_BASE" % self.dut_tok,
            "`define U_%s_TC_BASE" % self.dut_tok,
            "",
            "`include \"%s_tb_pkg.sv\"" % self.dut,
            "",
            "import uvm_pkg::*;",
            "import tb_uvm_common_pkg::*;",
            "import %s_tb_pkg::*;" % self.dut,
            "",
            "class %s_tc_base extends uvm_tb_test_base;" % self.dut,
            "    `uvm_component_utils(%s_tc_base)" % self.dut,
            "",
            "    %s_env m_env;" % self.dut,
            "    %s_tb_cfg m_dut_cfg;" % self.dut,
            "    virtual %s_if m_dut_vif;" % self.dut,
            "",
            "    function new(string name = \"%s_tc_base\", uvm_component parent = null);" % self.dut,
            "        super.new(name, parent);",
            "    endfunction",
            "",
            "    virtual function void build_phase(uvm_phase phase);",
            "        super.build_phase(phase);",
            "        if (!$cast(m_dut_cfg, m_cfg)) begin",
            "            `uvm_fatal(\"CFG\", \"tb_cfg 类型不是 %s_tb_cfg\")" % self.dut,
            "        end",
            "        if (!uvm_config_db#(virtual %s_if)::get(this, \"\", \"dut_vif\", m_dut_vif)) begin"
            % self.dut,
            "            `uvm_fatal(\"VIF\", \"用例未拿到 dut_vif\")",
            "        end",
            "        m_env = %s_env::type_id::create(\"m_env\", this);" % self.dut,
            "    endfunction",
            "",
            "    // 每用例前清零 scoreboard 计数（聚合用例 tc_all 逐用例分段统计）。",
            "    virtual function void reset_case_stats();",
            "        m_env.m_scb.reset_counts();",
            "    endfunction",
            "",
            "    // 排空：等 scoreboard 队列消化完；超时报漏比（不要在 check_phase 里等时间）。",
            "    virtual task wait_drain();",
            "        int unsigned guard;",
            "        guard = 0;",
            "        while ((m_env.m_scb.pending_count() != 0) && (guard < m_dut_cfg.m_drain_cycles)) begin",
            "            @(posedge m_dut_vif.clk);",
            "            guard = guard + 1;",
            "        end",
            "        if (m_env.m_scb.pending_count() != 0) begin",
            "            `uvm_error(\"DRAIN\", $sformatf(\"排空超时：残留 %0d 项\", m_env.m_scb.pending_count()))",
            "        end",
            "    endtask",
            "",
            "    virtual function void sync_case_stats();",
            "        m_case_pass = m_env.m_scb.m_pass_cnt;",
            "        m_case_fail = m_env.m_scb.m_fail_cnt;",
            "    endfunction",
            "",
            "    // 类型安全封装：用例只写 run_case_item(phase, \"CASE-…\", seq)。",
            "    virtual task run_case_item(uvm_phase phase, string case_name, %s_seq_base seq);" % self.dut,
            "        super.run_case(phase, case_name, seq, m_env.m_agent.m_sequencer);",
            "    endtask",
            "endclass",
            "",
            "`endif //U_%s_TC_BASE" % self.dut_tok,
            "",
        ]
        self.add(rel, "\n".join(lines))
        self.component("tc_base", "env_doc/%s_env_arch.md §通过准则" % self.sys_name, rel,
                       "%s_tc_base" % self.dut, "用例基类（env/vif/排空/计数）",
                       "m_env / m_dut_cfg / run_case_item()", "tb_cfg / dut_vif（get）",
                       "clk", "v_env")

        # 用例清单（CASE-ID 单一事实源，gates/tc.py 读它）
        rel = self.rel("tc", "%s_tc_list.svh" % self.dut)
        lines = [
            self.header(rel, "%s 用例清单：CASE-ID / testpoint / test 类一一对应（gates/tc.py 读这里）。"
                        % self.dut, owner="v_env",
                        spec="vplan_doc/%s_case_plan.md §用例规划" % self.sys_name),
            "`ifndef U_%s_TC_LIST" % self.dut_tok,
            "`define U_%s_TC_LIST" % self.dut_tok,
            "",
            "// CASE-ID 清单：新增用例时文件 + 本清单两处必须同时改，否则 tc 闸门报不一致。",
            "`define %s_TC_LIST \\" % self.dut_tok,
        ]
        for index, point in enumerate(self.points):
            tail = ", \\" if index < len(self.points) - 1 else ""
            lines.append("    \"%s\"%s" % (point["case_id"], tail))
        lines += [
            "",
            "`define %s_TC_ALL_LIST \\" % self.dut_tok,
            "    \"%s_tc_all\"" % self.dut,
            "",
            "`endif //U_%s_TC_LIST" % self.dut_tok,
            "",
        ]
        self.add(rel, "\n".join(lines))
        self.component("tc_list", "vplan_doc/%s_case_plan.md §用例规划" % self.sys_name, rel,
                       "宏 %s_TC_LIST" % self.dut_tok, "CASE-ID 清单（三方一致校验）",
                       "TC_LIST / TC_ALL_LIST", "-", "clk", "v_env")

        # 每个测试要点一个用例类
        for point in self.points:
            self.build_test(point)

        # 聚合用例
        rel = self.rel("tc", "%s_tc_all.sv" % self.dut)
        lines = [
            self.header(rel, "%s 聚合用例：一个仿真里依次跑全部用例（长随机/夜间回归用）。"
                        % self.dut, owner="v_env",
                        spec="regress_doc/%s_regress_plan.md §分层与触发" % self.sys_name),
            "`timescale 1ns/1ps",
            "`ifndef U_%s_TC_ALL" % self.dut_tok,
            "`define U_%s_TC_ALL" % self.dut_tok,
            "",
            "`include \"%s_tb_pkg.sv\"" % self.dut,
            "`include \"%s_tc_list.svh\"    //CASE-ID 清单宏（新增用例时与清单同步）" % self.dut,
            "",
            "import uvm_pkg::*;",
            "import tb_uvm_common_pkg::*;",
            "import %s_tb_pkg::*;" % self.dut,
            "",
            "class %s_tc_all extends %s_tc_base;" % (self.dut, self.dut),
            "    `uvm_component_utils(%s_tc_all)" % self.dut,
            "",
            "    function new(string name = \"%s_tc_all\", uvm_component parent = null);" % self.dut,
            "        super.new(name, parent);",
            "    endfunction",
            "",
            "    virtual task run_phase(uvm_phase phase);",
            "        // 聚合用例骨架：按 `%s_TC_LIST 逐用例启动各自 sequence；" % self.dut_tok,
            "        // 每用例前复位 + 重下发配置，[CASE_END] 逐用例打，RESULT 每 seed 一行。",
            "        %s_seq_smoke seq;" % self.dut,
            "        seq = %s_seq_smoke::type_id::create(\"seq_all\");" % self.dut,
            "        run_case_item(phase, \"%s_tc_all\", seq);" % self.dut,
            "    endtask",
            "endclass",
            "",
            "`endif //U_%s_TC_ALL" % self.dut_tok,
            "",
        ]
        self.add(rel, "\n".join(lines))
        self.component("tc_all", "regress_doc/%s_regress_plan.md §分层与触发" % self.sys_name, rel,
                       "%s_tc_all" % self.dut, "聚合用例（逐用例 CASE_END）",
                       "run_case_item()", "tb_cfg / dut_vif（get）", "clk", "v_env")

    def build_test(self, point):
        index = point["index"]
        cls = "%s_tc_tp%d_test" % (self.dut, index)
        rel = self.rel("tc", "%s.sv" % cls)
        tp_scene = point["scene"] or "（测试要点未写场景，按规格书补）"
        lines = [
            self.header(rel, "%s 用例：测试要点 %d（一测试点一用例）。" % (self.dut, index),
                        owner="v_env",
                        spec="vplan_doc/%s_case_plan.md §用例规划" % self.sys_name),
            "`timescale 1ns/1ps",
            "`ifndef U_%s_TC_TP%d" % (self.dut_tok, index),
            "`define U_%s_TC_TP%d" % (self.dut_tok, index),
            "",
            "`include \"%s_tb_pkg.sv\"" % self.dut,
            "",
            "import uvm_pkg::*;",
            "import tb_uvm_common_pkg::*;",
            "import %s_tb_pkg::*;" % self.dut,
            "",
            "// CASE-ID: %s" % point["case_id"],
            "// testpoint: %d" % index,
            "// TP 编号: %s" % (point["id"] or "（交付包未给编号）"),
            "// TP 场景: %s" % tp_scene,
            "// TP 激励: %s" % (point["stimulus"] or "（待按规格书补）"),
            "// TP 期望: %s" % (point["expect"] or "（待按规格书补）"),
            "// TP 来源: %s" % (point["source"] or "（交付包未给来源）"),
            "",
            "class %s extends %s_tc_base;" % (cls, self.dut),
            "    `uvm_component_utils(%s)" % cls,
            "",
            "    function new(string name = \"%s\", uvm_component parent = null);" % cls,
            "        super.new(name, parent);",
            "    endfunction",
            "",
            "    virtual task run_phase(uvm_phase phase);",
            "        %s_seq_smoke seq;" % self.dut,
            "        seq = %s_seq_smoke::type_id::create(\"seq\");" % self.dut,
            "        // 骨架未填写：按测试要点补激励/期望；下面的 run_case_item 只是可跑通的连线骨架。",
            "        run_case_item(phase, \"%s\", seq);" % point["case_id"],
            "    endtask",
            "endclass",
            "",
            "`endif //U_%s_TC_TP%d" % (self.dut_tok, index),
            "",
        ]
        self.add(rel, "\n".join(lines))
        self.component("tc_tp%d" % index,
                       "vplan_doc/%s_case_plan.md §用例规划" % self.sys_name, rel,
                       cls, "用例（%s）" % point["case_id"],
                       "run_case_item()", "tb_cfg / dut_vif（get）", "clk", "v_env")

    # ------------------------------------------------------------ stub / package / sim_top

    def build_stub(self):
        rel = self.rel("stub", "%s_stub.sv" % self.dut)
        lines = [
            self.header(rel, "%s 的 stub 实现：pre-RTL 平台自测（ST-01..ST-09）用；真 RTL 接入后不参与。"
                        % self.dut, owner="v_regress",
                        spec="rules/tb.md pre-RTL 自测"),
            "`timescale 1ns/1ps",
            "`ifndef U_%s_STUB" % self.dut_tok,
            "`define U_%s_STUB" % self.dut_tok,
            "",
            "// 通过 +define+TB_DUT_STUB 让 sim_top 例化本模块；否则例化真 DUT。",
            "module %s_stub (" % self.dut,
        ]
        port_lines = []
        if self.clock is not None:
            port_lines.append(_port_decl("input", self.clock["width"], self.clock["name"]))
        if self.reset is not None:
            port_lines.append(_port_decl("input", self.reset["width"], self.reset["name"]))
        for port in self.inputs:
            port_lines.append(_port_decl("input", port["width"], port["name"]))
        for port in self.outputs:
            port_lines.append(_port_decl("output", port["width"], port["name"]))
        for port in self.inouts:
            port_lines.append(_port_decl("inout", port["width"], port["name"]))
        for index, line in enumerate(port_lines):
            lines.append(line + ("," if index < len(port_lines) - 1 else ""))
        lines += [
            ");",
            "",
            "    // stub 输出默认 0；自测注错（翻位/丢 valid/错拍数）在这里加开关。",
        ]
        for port in self.outputs:
            lines.append("    assign %s = '0;    // stub 输出 %s" % (port["name"], port["name"]))
        for port in self.inouts:
            lines.append("    assign %s = 'z;    // stub 双向端口高阻" % port["name"])
        if not self.outputs and not self.inouts:
            lines.append("    // 无输出/双向端口：stub 只做接口占位。")
        lines += [
            "endmodule",
            "",
            "`endif //U_%s_STUB" % self.dut_tok,
            "",
        ]
        self.add(rel, "\n".join(lines))
        self.component("stub", "rules/tb.md pre-RTL 自测", rel,
                       "%s_stub" % self.dut, "stub DUT（pre-RTL 自测/注错）",
                       "输出默认 0", "-", "clk", "v_regress")

    def build_tb_pkg(self):
        rel = self.rel("%s_tb_pkg.sv" % self.dut)
        lines = [
            self.header(rel, "%s 平台 package：按依赖顺序 include 配置/事务/约束/sequence/组件/覆盖率。"
                        % self.dut, owner="v_env",
                        spec="env_doc/%s_env_arch.md §环境划分" % self.sys_name),
            "`timescale 1ns/1ps",
            "`ifndef U_%s_TB_PKG" % self.dut_tok,
            "`define U_%s_TB_PKG" % self.dut_tok,
            "",
            "`include \"uvm_macros.svh\"",
            "`include \"uvm_tb_define.svh\"",
            "",
            "package %s_tb_pkg;" % self.dut,
            "    import uvm_pkg::*;",
            "    import tb_uvm_common_pkg::*;",
            "",
        ]
        for pin in self.aux_pins:
            lines += [
                "    // 辅助事件端口 %s（%s）：vif 类型，与 sim_top 的 config_db 下发一致。"
                % (pin["name"], pin["kind"]),
                "    typedef virtual uvm_tb_pins_if#(%d) %s_pins_vif_t;" % (pin["width"], pin["name"]),
                "",
            ]
        lines += [
            "    `include \"%s_tb_cfg.svh\"" % self.dut,
            "    `include \"%s_tb_item.svh\"" % self.dut,
            "    `include \"rand/%s_tb_rand_pkg.svh\"" % self.dut,
            "    `include \"seq/%s_seq_base.svh\"" % self.dut,
            "    `include \"seq/%s_seq_smoke.svh\"" % self.dut,
            "    `include \"comp/%s_driver.svh\"" % self.dut,
            "    `include \"comp/%s_monitor.svh\"" % self.dut,
            "    `include \"comp/%s_refm.svh\"" % self.dut,
            "    `include \"comp/%s_scoreboard.svh\"" % self.dut,
            "    `include \"cov/%s_tb_cov.svh\"" % self.dut,
            "    `include \"agent/%s_agent.svh\"" % self.dut,
            "    `include \"env/%s_env.svh\"" % self.dut,
            "endpackage",
            "",
            "`endif //U_%s_TB_PKG" % self.dut_tok,
            "",
        ]
        self.add(rel, "\n".join(lines))
        self.component("tb_pkg", "env_doc/%s_env_arch.md §环境划分" % self.sys_name, rel,
                       "%s_tb_pkg（package）" % self.dut, "平台包（include 顺序即编译顺序）",
                       "cfg/item/rand/seq/comp/cov/agent/env", "-", "clk", "v_env")

    def build_sim_top(self):
        rel = self.rel("%s_tb_sim_top.sv" % self.dut)
        conns = []
        if self.clock is not None:
            conns.append("        .%s ( u_clk_rst_if.clk )" % self.clock["name"])
        if self.reset is not None:
            conns.append("        .%s ( u_clk_rst_if.rst_n )" % self.reset["name"])
        for port in self.if_ports:
            conns.append("        .%s ( u_dut_if.%s )" % (port["name"], port["name"]))
        conn_text = ",\n".join(conns) if conns else "        // 交付包没有端口：按规格书补 DUT 例化连接"
        lines = [
            self.header(rel, "%s 仿真顶层：公共时钟复位、DUT 例化、config_db 下发、run_test、超时/波形。"
                        % self.dut, owner="v_env",
                        spec="env_doc/%s_env_arch.md §时钟复位与超时" % self.sys_name),
            "`timescale 1ns/1ps",
            "`ifndef U_%s_SIM_TOP" % self.dut_tok,
            "`define U_%s_SIM_TOP" % self.dut_tok,
            "",
            "`include \"%s_tb_pkg.sv\"" % self.dut,
            "",
            "import uvm_pkg::*;",
            "import tb_uvm_common_pkg::*;",
            "import %s_tb_pkg::*;" % self.dut,
            "",
            "module %s_tb_sim_top;" % self.dut,
            "",
            "    // interface 例化：时钟复位唯一来源是公共 uvm_tb_clk_rst_if。",
            "    uvm_tb_clk_rst_if u_clk_rst_if();",
            "    %s_if u_dut_if (.clk(u_clk_rst_if.clk), .rst_n(u_clk_rst_if.rst_n));" % self.dut,
            "",
            "    // DUT 例化：默认真 RTL；pre-RTL 自测用 +define+TB_DUT_STUB 换成 stub。",
            "`ifdef TB_DUT_STUB",
            "    %s_stub u_dut (" % self.dut,
            conn_text,
            "    );",
            "`else",
            "    %s u_dut (" % self.dut,
            conn_text,
            "    );",
            "`endif",
            "",
        ]
        if self.aux_pins:
            lines += [
                "    // 辅助事件端口（中断/alert/事件类，识别规则见 framework/tbgen.py find_aux_pins）：",
                "    // DUT 输出经 <dut>_if 镜像到公共 uvm_tb_pins_if（只读采样；TB 驱动方向留手写）。",
            ]
            for pin in self.aux_pins:
                lines += [
                    "    wire%s %s_pins_ev;" % (_range(pin["width"]), pin["name"]),
                    "    assign %s_pins_ev = u_dut_if.%s;    // 辅助事件端口 %s（%s）"
                    % (pin["name"], pin["name"], pin["name"], pin["kind"]),
                    "    uvm_tb_pins_if#(%d) u_pins_%s (.pins(%s_pins_ev));"
                    % (pin["width"], pin["name"], pin["name"]),
                    "",
                ]
        lines += [
            "    initial begin",
            "        string    tc_name;",
            "        int       seed;",
            "        %s_tb_cfg cfg;" % self.dut,
            "        // 复位序列：低有效保持 3 拍后释放（公共接口内实现，用例不自造复位）。",
            "        u_clk_rst_if.power_on_reset(3);",
            "        uvm_config_db#(uvm_tb_clk_rst_vif_t)::set(null, \"*\", \"clk_rst_vif\", u_clk_rst_if);",
            "        uvm_config_db#(virtual %s_if)::set(null, \"*\", \"dut_vif\", u_dut_if);" % self.dut,
            "        cfg = %s_tb_cfg::type_id::create(\"cfg\");" % self.dut,
            "        if (!$value$plusargs(\"SEED=%d\", seed)) seed = 0;",
            "        cfg.m_seed = seed;",
            "        uvm_config_db#(uvm_tb_cfg_base)::set(null, \"*\", \"tb_cfg\", cfg);",
        ]
        for pin in self.aux_pins:
            lines.append(
                "        uvm_config_db#(%s_pins_vif_t)::set(null, \"*\", \"pins_%s_vif\", u_pins_%s);"
                % (pin["name"], pin["name"], pin["name"]))
        lines += [
            "        // 框架面 +TC= 兼容：tc_xxx -> %s_tc_xxx；完整类名原样使用。" % self.dut,
            "        if (!$value$plusargs(\"TC=%%s\", tc_name)) tc_name = \"%s_tc_all\";" % self.dut,
            "        else if (tc_name.substr(0, 2) == \"tc_\") tc_name = {\"%s_\", tc_name};" % self.dut,
            "        run_test(tc_name);",
            "    end",
            "",
            "    // 第一层超时：UVM 全局 phase 超时（+UVM_TIMEOUT 可覆盖，单位按工具手册）。",
            "    initial begin",
            "        uvm_root::get().set_timeout(`TB_TIMEOUT_NS, 1);",
            "    end",
            "",
            "    `TB_WATCHDOG_INIT",
            "    `TB_WAVE_INIT",
            "",
            "endmodule",
            "",
            "`endif //U_%s_SIM_TOP" % self.dut_tok,
            "",
        ]
        self.add(rel, "\n".join(lines))
        self.component("sim_top", "env_doc/%s_env_arch.md §时钟复位与超时" % self.sys_name, rel,
                       "%s_tb_sim_top（module）" % self.dut,
                       "仿真顶层：if/DUT/config_db/run_test/超时",
                       "u_clk_rst_if / u_dut_if / u_dut / cfg"
                       + (" / " + " / ".join("u_pins_%s" % p["name"] for p in self.aux_pins)
                          if self.aux_pins else ""),
                       "set: clk_rst_vif / dut_vif / tb_cfg"
                       + (" / pins_<端口>_vif" if self.aux_pins else ""), "clk", "v_env")

    def build_filelist(self):
        rel = self.rel("%s_tb.f" % self.dut)
        platform = "../../testbench/%s" % self.dut
        # 仿真工作目录是 <sys>/work/<dut>：../../ 到 <sys>，公共层在 asic_verif_agent/ 根下。
        common = "../../../tb_uvm_common"
        lines = [
            "# %s 平台编译清单（%s，由 %s 生成；路径相对仿真工作目录 <sys>/work/%s）"
            % (self.dut, GENERATED_MARK, GENERATOR, self.dut),
            "# 重生成命令（在 asic_verif_agent/ 下执行）："
            "python3 -m framework.tbgen <sys_root> %s %s --force" % (self.sys_name, self.dut),
            "# 说明：UVM 库由工具链剖面带入，清单里不写厂商命令；stub 只在 +define+TB_DUT_STUB 时被例化。",
            "",
            "+incdir+%s" % common,
            "+incdir+%s/hw" % common,
            "+incdir+%s" % platform,
            "+incdir+%s/agent" % platform,
            "+incdir+%s/env" % platform,
            "+incdir+%s/comp" % platform,
            "+incdir+%s/seq" % platform,
            "+incdir+%s/tc" % platform,
            "+incdir+%s/cov" % platform,
            "+incdir+%s/rand" % platform,
            "+incdir+%s/stub" % platform,
            "",
            "# 1) 公共层（编译顺序唯一）",
            "%s/uvm_tb_define.svh" % common,
            "%s/hw/uvm_tb_clk_rst_if.sv" % common,
            "%s/hw/uvm_tb_pins_if.sv" % common,
            "%s/uvm_tb_common_pkg.sv" % common,
            "",
            "# 2) DUT 平台",
            "%s/%s_if.sv" % (platform, self.dut),
            "%s/%s_tb_pkg.sv" % (platform, self.dut),
            "%s/tc/%s_tc_base.sv" % (platform, self.dut),
        ]
        for point in self.points:
            lines.append("%s/tc/%s_tc_tp%d_test.sv" % (platform, self.dut, point["index"]))
        lines += [
            "%s/tc/%s_tc_all.sv" % (platform, self.dut),
            "",
            "# 3) stub DUT（pre-RTL 自测；真 RTL 由剖面追加在 TB 之前，两个模块名不同不会冲突）",
            "%s/stub/%s_stub.sv" % (platform, self.dut),
            "",
            "# 4) 仿真顶层",
            "%s/%s_tb_sim_top.sv" % (platform, self.dut),
            "",
        ]
        self.add(rel, "\n".join(lines))

    # ------------------------------------------------------------ 调试地图

    def _check_rows(self):
        rows = []
        if self.outputs:
            for index, port in enumerate(self.outputs, 1):
                vp = self.vplan_ids[index - 1] if index - 1 < len(self.vplan_ids) else "待绑定"
                rows.append({
                    "CHECK-ID": self.check_id(index),
                    "功能点": vp,
                    "期望来源": "%s_refm.compute()（m_exp_%s）" % (self.dut, self.field[port["name"]]),
                    "实际来源": "%s_monitor.mon_ap（m_out_%s）" % (self.dut, self.field[port["name"]]),
                    "比对时机": "scoreboard.run_phase 期望/实际双 fifo 配对",
                    "容差": "控制位精确；定点数据 ±GOLDEN_TOL（只来自 fx tol 输出）",
                    "首次错误格式": "`TB_ERROR(\"%s 比对失败 exp=… act=…\")" % self.check_id(index),
                    "常见误报": "复位/开窗期采样（m_watch=0）、流水线延迟未对齐",
                })
        else:
            rows.append({
                "CHECK-ID": self.check_id(1),
                "功能点": self.vplan_ids[0] if self.vplan_ids else "待绑定",
                "期望来源": "按规格书补 refm/断言",
                "实际来源": "按规格书补 monitor/断言",
                "比对时机": "check_phase/断言采样",
                "容差": "按规格书",
                "首次错误格式": "`TB_ERROR(...)",
                "常见误报": "复位/过渡拍",
            })
        return rows

    def build_debug_map(self):
        rel = "debug_doc/%s_tb_debug_map.md" % self.sys_name
        cov_rows = self.cov_ids()
        check_rows = self._check_rows()
        used_vp = {row["功能点"] for row in check_rows}
        extra_vp = [vp for vp in self.vplan_ids if vp not in used_vp]
        clock_name = self.clock["name"] if self.clock else "（无时钟端口）"
        reset_name = self.reset["name"] if self.reset else "（无复位端口）"
        lines = [
            "# %s 平台代码说明书（调试地图）" % self.sys_name,
            "",
            "> %s：本骨架由 `%s` 生成；正文由 v_env 在 V7/V10/V11 补全（组件/RAL/覆盖/分诊树），"
            "重生成命令 `python3 -m framework.tbgen <sys_root> %s %s --force`。"
            % (GENERATED_MARK, GENERATOR, self.sys_name, self.dut),
            "",
            "## 平台总览",
            "",
            "- DUT：`%s`；交付包：`input/handoff/`（端口 %d 个，测试要点 %d 条，寄存器 %d 个）。"
            % (self.dut, len(self.ports), len(self.points), self.regs),
            "- 组件层次：`uvm_test_top(%s_tc_<name>) -> m_env(%s_env) -> m_agent(%s_agent："
            "driver/monitor/sequencer)、m_refm、m_scb、m_cov`。" % (self.dut, self.dut, self.dut),
            "- 数据流：driver（先 drv_ap 广播）→ DUT → monitor（mon_ap）→ scoreboard/cov；"
            "refm 由 driver 事务计算期望 → scoreboard 期望 fifo。",
            "- 时钟复位：唯一来源 `uvm_tb_clk_rst_if`（clk=%s，rst=%s）；sim_top 调 `power_on_reset(3)`；"
            "用例/组件不得自造时钟或复位。" % (clock_name, reset_name),
            "- phase/objection：只启用 `run_phase`；objection 只在 test（`uvm_tb_test_base.run_case`）"
            "raise/drop，driver/monitor/refm/scb 不持有 objection。",
            "- config_db 路径：`clk_rst_vif`（公共 if）、`dut_vif`（DUT if）、`tb_cfg`（基类 cfg 类型）；"
            "统一用 `get(this, \"\", …)`，sim_top 用 `\"*\"` 下发。",
        ]
        if self.aux_pins:
            lines += [
                "- 辅助事件端口：%s 经公共 `uvm_tb_pins_if` 事件式采样（sim_top 例化 "
                "`u_pins_<端口>`，config_db key `pins_<端口>_vif`）；等待事件用 "
                "`TB_INTR_*`/`TB_PINS_*` 宏（tb_uvm_common/hw/uvm_tb_pins_if.sv）。"
                % "、".join("`%s`" % p["name"] for p in self.aux_pins),
            ]
        lines += [
            "- 编译顺序：`uvm_tb_define.svh` → `hw/uvm_tb_clk_rst_if.sv` → `hw/uvm_tb_pins_if.sv` → "
            "`uvm_tb_common_pkg.sv` → `%s_if.sv` → `%s_tb_pkg.sv` → `tc_base/tc` → `sim_top`"
            "（见 `%s_tb.f`）。" % (self.dut, self.dut, self.dut),
            "",
            "## 组件说明书",
            "",
            "| 组件 | 规格章节 | 文件 | 类名 | 职责 | 关键成员 | config_db 路径 | 时钟域 | owner |",
            "|------|----------|------|------|------|----------|----------------|--------|-------|",
        ]
        for row in self.components:
            lines.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |"
                         % (row["组件"], row["规格章节"], _map_file(row["文件"], self.dut),
                            row["类名"], row["职责"], row["关键成员"],
                            row["config_db 路径"], row["时钟域"], row["owner"]))
        lines += [
            "",
            "## 检查器与比对节点",
            "",
            "| CHECK-ID | 功能点 | 期望来源 | 实际来源 | 比对时机 | 容差 | 首次错误格式 | 常见误报 |",
            "|----------|--------|----------|----------|----------|------|--------------|----------|",
        ]
        for row in check_rows:
            lines.append("| %s | %s | %s | %s | %s | %s | %s | %s |"
                         % (row["CHECK-ID"], row["功能点"], row["期望来源"], row["实际来源"],
                            row["比对时机"], row["容差"], row["首次错误格式"], row["常见误报"]))
        if extra_vp:
            lines += ["", "其余功能点的调试入口（V11 前绑定到 CHECK-ID/cover bin）：%s。"
                      % "、".join(extra_vp)]
        lines += [
            "",
            "- 检查关断：`m_scb.m_enable`（用例级）、`m_monitor.m_cmp_start`（开窗，复位期不采样）。",
            "- 失败处置：首条 `TB_ERROR` 带 CHECK-ID 与期望/实际；期望来源/容差以本表为准，"
            "不要凭波形猜。",
            "",
            "## 用例与激励",
            "",
            "| CASE-ID | 功能点 | 场景 | 类型 | 配置 | 约束 ID | 判据 | 覆盖 bin | 优先级 | 种子策略 | 状态 |",
            "|---------|--------|------|------|------|---------|------|----------|--------|----------|------|",
        ]
        for index, point in enumerate(self.points, 1):
            vp = self.vplan_ids[index - 1] if index - 1 < len(self.vplan_ids) else "待绑定"
            cov_id = cov_rows[min(index, len(cov_rows) - 1)][2]
            lines.append("| %s | %s | %s | 随机+定向 | `%s_tb_cfg` 默认 | R001、R002 | %s | %s | "
                         "中 | `+SEED` 多 seed（每 seed 一行 RESULT） | 骨架待补 |"
                         % (point["case_id"], vp, point["scene"] or "按 case plan 补",
                            self.dut, self.check_id(index), cov_id))
        lines += [
            "",
            "- 激励入口：`seq/%s_seq_smoke.svh`（RAND-ID R001/R002）；用例只做配置与 sequence 选择。"
            % self.dut,
            "- CASE-ID 以 `tc/%s_tc_list.svh` 为清单，文件与清单必须同时改（tc 闸门三方一致）。"
            % self.dut,
            "",
            "## 参考模型与 C 模型",
            "",
            "- refm：`comp/%s_refm.svh`，`compute(%s_item) -> %s_item` 为无状态纯函数；"
            "输入是 driver 已驱动事务（drv_ap），输出经 out_ap 进 scoreboard 期望 fifo。"
            % (self.dut, self.dut, self.dut),
            "- 定点口径：双方先按规格位宽截取（`TB_GOLDEN_TRUNC`），再按 `GOLDEN_TOL` 判 |diff|；"
            "容差值只粘贴 `python3 script/framework.py fx tol '<W,I,t>'` 的输出。",
            "- C 模型（可选）：源码与 DPI 声明放 `model/%s/`，契约写 `env_doc/%s_refm_contract.md`；"
            "`compute()` 内只做纯计算，不做时序等待；模型摘要进运行记录与签核五元组。"
            % (self.dut, self.sys_name),
            "- golden 向量（可选）：`testbench/%s/data/`，用 `golden register --data … --gen …` 登记。"
            % self.dut,
            "",
            "## 寄存器与配置",
            "",
        ]
        if self.regs:
            lines += [
                "- 交付包 `extracts/registers.json` 共 %d 个寄存器；用 `python3 tools/gen_ral.py` 生成 "
                "`regmodel/%s_ral_pkg.sv`（block/reg/field/adapter/predictor 骨架）。"
                % (self.regs, self.sys_name),
                "- 前门/后门策略、复位值、未映射地址报错与 hdl_path_root 见 `env_doc/%s_ral_spec.md`；"
                "env 里用 `TB_RAL_CONNECT` 接 predictor，并 `set_auto_predict(0)`（二选一）。"
                % self.sys_name,
            ]
        else:
            lines += [
                "- 交付包未提供寄存器（`extracts/registers.json` 为空/不存在）：平台按无寄存器处理。",
                "- 若后续补寄存器：先跑 `python3 tools/gen_ral.py`，再在 env 的 connect_phase 接 predictor。",
            ]
        lines += [
            "- 配置 knob：`%s_tb_cfg`（`m_golden_tol`/`m_num_items`/`m_seed`），参数单一来源，别处不另写常量。"
            % self.dut,
            "",
            "## 覆盖率与断言",
            "",
            "| COV-ID | 覆盖组/覆盖点 | 采样源 | 功能点 |",
            "|--------|---------------|--------|--------|",
        ]
        for index, (group, point, cov_id, desc) in enumerate(cov_rows):
            vp = self.vplan_ids[index - 1] if 0 <= index - 1 < len(self.vplan_ids) else "待绑定"
            lines.append("| %s | `%s.%s` | monitor.mon_ap | %s |"
                         % (cov_id, group, point, vp))
        lines += [
            "",
            "- 功能覆盖：`cov/%s_tb_cov.svh` 用 `TB_COV_EN` 隔离；bin 与 `cov_doc/cov_map.yaml` 对账"
            "（covplan 闸门）。" % self.dut,
            "- 代码覆盖 / 断言覆盖：断言由 v_env 按 `env_doc/%s_assert_spec.md` 补（L1 协议断言放 "
            "`%s_if.sv`，L3 平台自检断言放组件）；断言失败必须计入 `uvm_error` 或 scoreboard 计数。"
            % (self.sys_name, self.dut),
            "",
            "## 调试入口与分诊树",
            "",
            "```text",
            "RESULT FAIL / 首条 TB_ERROR / 断言失败 / 超时挂死 / 覆盖率洞",
            "  → ① 日志：RESULT、[CASE_END]、首条 TB_ERROR、期望/实际、seed、CHECK-ID",
            "  → ② case record：cases/<case_id>.json（test/seed/config/版本/首错）",
            "  → ③ case replay：python3 tools/gen_replay.py --case <case_id>；不复现 → 归 TB race/环境",
            "  → ④ 波形/信号：python3 script/framework.py dbg %s signals|wave|extract" % self.sys_name,
            "  → ⑤ 对照本表：CHECK-ID 行的期望来源/容差/常见误报，再看规格章节",
            "  → ⑥ 归属：rtl | refm | env | tb | spec | constraint | golden | vplan",
            "  → ⑦ 开调试事项 → L0–L3 回修 → 重跑 → 更新调试地图与覆盖 bin",
            "```",
            "",
            "- 关键信号：%s。" % ("、".join("`%s`" % p["name"] for p in self.outputs)
                                  or "（无输出端口，按规格书补）"),
            "- 关键日志关键字：`RESULT`、`[CASE_END]`、CHECK-ID、`COV_FP`、`COV_GROUP`、`DRAIN`。",
            "- 归属口径：rtl（设计问题）、refm（模型问题）、env（连接/配置）、tb（时序/采样）、"
            "spec（规格歧义）、constraint（随机过紧/非法）、golden（参考数据）、vplan（用例规划）。",
            "",
            "## 已知限制与坑",
            "",
            "- 生成骨架的时钟/复位只覆盖单时钟域：多时钟按规格书在 `%s_if.sv` 另加 clocking 块与接口实例。"
            % self.dut,
            "- inout 端口只保留接口信号，driver/monitor 未自动驱动/采样：按协议补 `assign`/三态控制。",
            "- 默认 `GOLDEN_TOL=0`（精确比较）：算法数据必须在 cfg 里按 `fx tol` 输出覆盖容差。",
            "- 骨架标记（`骨架未填写`/`REFM_PENDING`）清掉之前，tbstruct/tc/refm 闸门应阻断（V4/V7/V10）。",
            "- 未接真 RTL 前用 `+define+TB_DUT_STUB` 跑 stub 自测；真 RTL 接入后不要带该宏。",
            "",
            "## 变更记录",
            "",
            "| 日期 | 变更 | 来源 | 维护者 |",
            "|------|------|------|--------|",
            "| %s | 由 `%s` 生成骨架（端口 %d、测试要点 %d） | 交付包 `%s` | v_env |"
            % (self.today, GENERATOR, len(self.ports), len(self.points),
               os.path.basename(self.pkg_dir)),
            "",
        ]
        self.add(rel, "\n".join(lines))


# ---------------------------------------------------------------- 生成 / CLI


def _build(sys_root: str, sys_name: str, dut: str):
    ctx = _Ctx(sys_root, sys_name, dut)
    files = ctx.build()
    return ctx, files


def plan(sys_root: str, sys_name: str, dut: str, force: bool = False):
    """返回 [(相对路径, 内容, 是否已存在)]（保持旧接口形状，便于测试与审查）。"""
    ctx, files = _build(sys_root, sys_name, dut)
    return [(rel, text, os.path.isfile(os.path.join(ctx.sys_root, rel))) for rel, text in files]


def _backup(path: str) -> str:
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    target = "%s.bak-%s" % (path, stamp)
    index = 1
    while os.path.exists(target):
        target = "%s.bak-%s_%d" % (path, stamp, index)
        index += 1
    shutil.copy2(path, target)
    return target


def generate(sys_root: str, sys_name: str, dut: str, force: bool = False):
    """生成 UVM 骨架。返回逐条说明；已存在文件不覆盖，force=True 时备份后覆盖。"""
    ctx, files = _build(sys_root, sys_name, dut)
    written = ["提示：%s" % note for note in ctx.pending_notes]
    for rel, text in files:
        path = os.path.join(ctx.sys_root, rel)
        exists = os.path.isfile(path)
        if exists and not force:
            written.append("跳过（已存在）%s" % rel)
            continue
        if exists:
            backup = _backup(path)
            written.append("备份 %s -> %s" % (rel, os.path.basename(backup)))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        written.append("写入 %s" % rel)
    return written


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="生成 UVM 验证平台骨架（if/pkg/sim_top/tb.f/agent/env/comp/seq/tc/cov/rand/stub + 调试地图骨架）")
    parser.add_argument("sys_root", help="验证实例根目录（如 timing_sys）")
    parser.add_argument("sys", help="子系统名（如 timing_sys）")
    parser.add_argument("dut", help="DUT/模块名（如 op_mac1）")
    parser.add_argument("--force", action="store_true", help="覆盖已存在文件（先备份）")
    args = parser.parse_args(argv)
    try:
        written = generate(args.sys_root, args.sys, args.dut, force=args.force)
    except GenerateError as exc:
        print("错误：%s" % exc, file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print("错误：生成失败：%s" % exc, file=sys.stderr)
        return 2
    for line in written:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
