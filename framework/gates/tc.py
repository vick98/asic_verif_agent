# 作者：vick
# 邮箱：ykun@yk9811.com

"""UVM 用例闸门（TC1–TC5 + T0–T6 语义）：规划↔test、注册、骨架、seed。"""

import os
import re

from framework.gates.common import (
    files_under, finding, read, read_rel, table_by_header,
)
from framework.tbgen import SKELETON_MARKS


def _case_ids(base, name):
    text = read_rel(base, "vplan_doc/%s_case_plan.md" % name)
    _headers, rows = table_by_header(text, "CASE-ID", "功能点")
    ids = set()
    for row in rows:
        match = re.search(r"CASE-[A-Za-z0-9_]+-\d{3}(?:-\d+)?", " ".join(row))
        if match:
            ids.add(match.group(0))
    return ids


def _platforms(base):
    tb = os.path.join(base, "testbench")
    if not os.path.isdir(tb):
        return []
    return [name for name in sorted(os.listdir(tb))
            if os.path.isdir(os.path.join(tb, name))
            and any(fn.endswith("_tb_pkg.sv") for fn in os.listdir(os.path.join(tb, name)))]


def referenced_platforms(filelist):
    """`<sys>_tb.f` 里引用的平台目录名；清单不存在时返回 None。"""
    if not filelist or not os.path.isfile(filelist):
        return None
    names = set()
    with open(filelist, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            for matched in re.finditer(r"testbench/([A-Za-z_]\w*)/", line):
                names.add(matched.group(1))
    return names or None


def case_count(sys_root, dut="", only=None):
    """平台用例数：优先 tc_list 的 CASE-ID 数，否则 `*_test.sv` 文件数。"""
    total = 0
    tb = os.path.join(sys_root, "testbench")
    if not os.path.isdir(tb):
        return 0
    for platform in sorted(os.listdir(tb)):
        path = os.path.join(tb, platform)
        if not os.path.isdir(path) or (dut and platform != dut):
            continue
        if only is not None and platform not in only:
            continue
        tc_dir = os.path.join(path, "tc")
        listed = 0
        files = 0
        if os.path.isdir(tc_dir):
            for fn in sorted(os.listdir(tc_dir)):
                if fn.endswith("tc_list.svh"):
                    body = read(os.path.join(tc_dir, fn))
                    listed = max(listed, len(set(re.findall(
                        r"CASE-[A-Za-z0-9_]+-\d{3}(?:-\d+)?", body))))
                elif fn.endswith("_test.sv"):
                    files += 1
        total += listed or files
    return total


def scan(root, name, stop, state, base):
    findings = []
    platforms = _platforms(base)
    if not platforms:
        return [finding("T0", "testbench/", "没有 UVM 平台")]
    planned = _case_ids(base, name)
    for dut in platforms:
        tc_dir = "testbench/%s/tc/" % dut
        files = files_under(base, tc_dir.rstrip("/"))
        test_files = [fn for fn in files if fn.endswith("_test.sv")]
        if not test_files:
            findings.append(finding("T1", tc_dir, "没有 *_test.sv 用例"))
            continue
        listed = set()
        for fn in files:
            if fn.endswith("tc_list.svh") or fn.endswith("_tc_list.svh"):
                for cid in re.findall(r"CASE-[A-Za-z0-9_]+-\d{3}(?:-\d+)?",
                                      read(os.path.join(base, fn))):
                    listed.add(cid)
        found = set()
        for rel in test_files:
            text = read(os.path.join(base, rel))
            if "`uvm_component_utils" not in text:
                findings.append(finding("T2", rel, "test 类没有 `uvm_component_utils 注册"))
            if any(mark in text for mark in SKELETON_MARKS):
                findings.append(finding("T6", rel, "仍有骨架标记"))
            match = re.search(r"CASE-[A-Za-z0-9_]+-\d{3}(?:-\d+)?", text)
            if match:
                found.add(match.group(0))
            if re.search(r"ntb_random_seed\s*=\s*\d+|\+SEED=\d+", text):
                findings.append(finding("TC4", rel, "test 里写死了 seed，应由运行参数注入"))
        if planned:
            missing = sorted(planned - found - listed)
            if missing:
                findings.append(finding("TC1", tc_dir, "规划用例没有对应 test：%s" % "、".join(missing)))
        bodies = [read(os.path.join(base, fn)) for fn in test_files]
        for item in listed:
            if not any(item in body for body in bodies):
                findings.append(finding("TC5", tc_dir, "tc_list 里的 %s 没有在 test 文件的 CASE-ID 锚点中出现" % item))
    return findings
