# 作者：vick
# 邮箱：ykun@yk9811.com

"""平台规格闸门。

行 3（VSPEC）：配置流程/驱动流程/比对节点三类规格 + 规格级引用闭合
（CFG→HC、FLOW→CFG/HC、CHECK→VP、case→CHECK；方案 §6.3）；行 4（平台骨架）
沿用 VA1–VA5 环境架构检查；行 7（配置驱动）核 CFG/FLOW 实现锚点。
CHECK 的实现落点归 V8（refm 闸门 VG8）。
"""

import json
import os
import re

from framework.gates.common import (
    all_tables, cell, column, finding, read_rel, table_by_header,
)
from framework.gates.handoff import load_handoff


def _package(base):
    manifest, pkg_dir, _findings = load_handoff(base)
    return manifest, pkg_dir


def _json(pkg_dir, rel):
    if not pkg_dir:
        return None
    path = os.path.join(pkg_dir, rel)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def scan(root, name, stop, state, base):
    sid = int(stop["id"])
    if sid == 3:
        # 行 3（VSPEC）：三类规格 + 规格级引用闭合（方案 §6.3）。
        # 不查平台代码——实现落点归 V7（CFG/FLOW 锚点）与 V8（CHECK 落点）。
        return _scan_vspec(base, name)
    if sid == 7:
        # 行 7（配置驱动与 UVM 组件实现）：CFG/FLOW 实现锚点核对。
        return _scan_env_arch(root, name, stop, state, base) + _scan_impl_anchors(base, name)
    return _scan_env_arch(root, name, stop, state, base)


CFG_ID = r"CFG-[A-Za-z0-9_]+-\d{3}"
FLOW_ID = r"FLOW-[A-Za-z0-9_]+-\d{3}"
CHECK_ID = r"CHECK-[A-Za-z0-9_]+-\d{3}"
HC_ID = r"HC-[A-Za-z0-9_]+-\d{3}"
VP_ID_RE = r"VP-[A-Za-z0-9_]+-\d{3}"


def _ids(text, pattern):
    return set(re.findall(pattern, text or ""))


def _row_ids(rows, pattern):
    out = set()
    for row in rows:
        out |= _ids(" ".join(str(c) for c in row), pattern)
    return out


def _vplan_text(base, name):
    return read_rel(base, "vplan_doc/%s_vplan.md" % name)


def _scan_vspec(base, name):
    """V3：三类结构化规格 + 规格级引用闭合（方案 §6.3）。

    - CFG/FLOW/CHECK 三张 ID 表各就各位（VS1）；
    - CFG → HC、FLOW → CFG/HC、CHECK → VP、case → CHECK 逐 ID 引用闭合（VS3）：
      规格引用的上游 ID 必须在 VPLAN/本规格里存在，用例引用的 CHECK 必须登记。
    不要求 CHECK 在 env_doc/平台代码出现——那是 V8 的实现落点判据（VG8）。
    """
    rel = "vplan_doc/%s_vspec.md" % name
    text = read_rel(base, rel)
    findings = []
    if not text:
        return [finding("VS0", rel, "缺少 VSPEC %s" % rel)]
    cfg_headers, cfg_rows = table_by_header(text, "CFG-ID")
    flow_headers, flow_rows = table_by_header(text, "FLOW-ID")
    check_headers, check_rows = table_by_header(text, "CHECK-ID")
    for headers, rows, what in ((cfg_headers, cfg_rows, "配置流程"),
                                (flow_headers, flow_rows, "DUT 工作与驱动流程"),
                                (check_headers, check_rows, "比对节点")):
        if not rows:
            findings.append(finding("VS1", rel,
                                    "缺 %s 规格（%s 表）——平台实现（V7/V8）与"
                                    "用例基线都从这里引用"
                                    % (what, (headers or ["?"])[0])))
    vplan = _vplan_text(base, name)
    if not vplan:
        findings.append(finding("VS3", rel, "缺 VPLAN：VSPEC 的引用闭合没有上游事实源"))
        return findings
    hc_ids = _ids(vplan, HC_ID)
    vp_ids = _ids(vplan, VP_ID_RE)
    cfg_ids = _row_ids(cfg_rows, CFG_ID)
    # CFG → HC：配置流程引用的硬件约束必须在 VPLAN 的 HC 清单里。
    for row in cfg_rows:
        for hid in sorted(_ids(" ".join(str(c) for c in row), HC_ID)):
            if hid not in hc_ids:
                findings.append(finding("VS3", rel,
                                        "配置流程 %s 引用的硬件约束 %s 不在 VPLAN HC 清单"
                                        % (cell(row, column(cfg_headers, "CFG-ID")) or "（行）", hid)))
    # FLOW → CFG/HC：驱动流程引用的配置流程与硬件约束必须存在。
    for row in flow_rows:
        for cid in sorted(_ids(" ".join(str(c) for c in row), CFG_ID)):
            if cid not in cfg_ids:
                findings.append(finding("VS3", rel,
                                        "驱动流程引用的配置流程 %s 不在本 VSPEC 的 CFG 表" % cid))
        for hid in sorted(_ids(" ".join(str(c) for c in row), HC_ID)):
            if hid not in hc_ids:
                findings.append(finding("VS3", rel,
                                        "驱动流程引用的硬件约束 %s 不在 VPLAN HC 清单" % hid))
    # CHECK → VP：比对节点关联的功能点必须在 VPLAN 功能点清单里。
    for row in check_rows:
        for vid in sorted(_ids(" ".join(str(c) for c in row), VP_ID_RE)):
            if vid not in vp_ids:
                findings.append(finding("VS3", rel,
                                        "比对节点引用的功能点 %s 不在 VPLAN 功能点清单" % vid))
    # case → CHECK：用例（case_plan + 迭代目录）引用的 CHECK-ID 必须在 CHECK 表登记。
    registered = _row_ids(check_rows, CHECK_ID)
    used = _ids(read_rel(base, "vplan_doc/%s_case_plan.md" % name), CHECK_ID)
    import os
    it_dir = os.path.join(base, "case_iterations")
    if os.path.isdir(it_dir):
        for fn in sorted(os.listdir(it_dir)):
            if fn.endswith(".yaml"):
                with open(os.path.join(it_dir, fn), encoding="utf-8",
                          errors="replace") as fh:
                    used |= _ids(fh.read(), CHECK_ID)
    for cid in sorted(used - registered):
        findings.append(finding("VS3", rel,
                                "用例引用的比对节点 %s 未在 VSPEC CHECK 表登记" % cid))
    return findings


def _scan_impl_anchors(base, name):
    """V7：CFG/FLOW 实现锚点——agent_spec 与平台代码必须逐 ID 接住规格。"""
    rel = "vplan_doc/%s_vspec.md" % name
    text = read_rel(base, rel)
    findings = []
    if not text:
        return [finding("VS0", rel, "缺少 VSPEC %s" % rel)]
    _h, cfg_rows = table_by_header(text, "CFG-ID")
    _h, flow_rows = table_by_header(text, "FLOW-ID")
    anchor = read_rel(base, "env_doc/%s_agent_spec.md" % name)
    import os
    comp_dir = os.path.join(base, "testbench")
    comp_text = ""
    if os.path.isdir(comp_dir):
        for dirpath, dirnames, files in os.walk(comp_dir):
            for fn in files:
                if fn.endswith((".sv", ".svh", ".v")):
                    with open(os.path.join(dirpath, fn), encoding="utf-8",
                              errors="replace") as fh:
                        comp_text += fh.read()
    for kind, rows, pattern in (("配置流程", cfg_rows, CFG_ID),
                                ("驱动流程", flow_rows, FLOW_ID)):
        for wid in sorted(_row_ids(rows, pattern)):
            if wid not in anchor and wid not in comp_text:
                findings.append(finding("VS4", "env_doc/%s_agent_spec.md" % name,
                                        "%s %s 在 agent_spec 与平台代码中都没有实现锚点"
                                        % (kind, wid)))
    return findings


def _scan_env_arch(root, name, stop, state, base):
    rel = "env_doc/%s_env_arch.md" % name
    text = read_rel(base, rel)
    findings = []
    if not text:
        return [finding("VA0", rel, "缺少环境架构 %s" % rel)]
    manifest, pkg_dir = _package(base)
    extracts = _json(pkg_dir, "extracts/ports.json") if pkg_dir else None
    # VA1：DUT 端口表 vs 交付包 extracts/ports.json
    port_rows = []
    for headers, rows in all_tables(text):
        if headers and headers[0] in ("名字", "端口", "端口名"):
            port_rows = rows
            break
    if extracts:
        expected = {str(item.get("name")) for item in extracts if item.get("name")}
        got = {row[0].strip("`") for row in port_rows if row and row[0]}
        missing = sorted(expected - got)
        extra = sorted(got - expected)
        if missing:
            findings.append(finding("VA1", rel, "环境架构端口表缺交付包端口：%s" % "、".join(missing[:8])))
        if extra:
            findings.append(finding("VA1", rel, "环境架构端口表多出交付包没有的端口：%s" % "、".join(extra[:8])))
    elif not port_rows:
        findings.append(finding("VA1", rel, "缺端口表，且交付包没有 extracts/ports.json 可比对", level="hint"))
    # VA2：环境划分表
    env_headers, env_rows = table_by_header(text, "agent", "env")
    if not env_headers:
        env_headers, env_rows = table_by_header(text, "环境")
    if not env_rows:
        findings.append(finding("VA2", rel, "环境划分章没有 agent/env 表"))
    # VA3：通过准则
    if "通过准则" not in text:
        findings.append(finding("VA3", rel, "缺通过准则 chapter/内容"))
    else:
        for word in ("scb", "scoreboard", "sva", "golden", "c_model"):
            if word in text.lower():
                break
        else:
            findings.append(finding("VA3", rel, "通过准则没有落到 scb/sva/golden/c_model"))
    # VA4：配置轴
    if "配置" not in text:
        findings.append(finding("VA4", rel, "缺配置与寄存器内容"))
    # VA5：DUT 顶层
    if manifest:
        sys_name = str((manifest.get("source") or {}).get("sys") or "")
        if sys_name and sys_name not in text:
            findings.append(finding("VA5", rel, "未提到交付包来源子系统 %s 的 DUT 顶层/层次" % sys_name,
                                    level="hint"))
    return findings
