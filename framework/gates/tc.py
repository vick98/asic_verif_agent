# 作者：vick
# 邮箱：ykun@yk9811.com

"""UVM 用例闸门（TC1–TC5 + T0–T6 语义）：规划↔test、注册、骨架、seed。

verification-flow-rework（方案 §2.2）：本闸门只强制**基础用例**有对应 test——
规划↔test 的对账范围是 case catalog 的 basic 层级；advanced/enhanced/directed
属迭代 backlog，不阻断 V10（由 V13/V14 的迭代回归对账）。
"""

import os
import re

from framework.gates import case_catalog
from framework.gates.common import (
    files_under, finding, read, read_rel, table_by_header,
)
from framework.tbgen import SKELETON_MARKS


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


def case_count(sys_root, dut="", only=None, include_it=False):
    """平台用例数：优先 tc_list 的 CASE-ID 数，否则 `*_test.sv` 文件数。

    include_it=True 时把迭代增量目录 tc/it/ 的 tc_list 与 test 一并计入
    （scenario=sys 的 active 集口径）；冒烟口径（scenario=smoke）保持基础集。
    """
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
        scan_dirs = [tc_dir]
        it_dir = os.path.join(tc_dir, "it")
        if include_it and os.path.isdir(it_dir):
            scan_dirs.append(it_dir)
        # 基础与迭代目录分别累计（不是 max）：active 集口径 = 两个目录的并集，
        # 取 max 会把"基础 tc_list 3 条 + 迭代 tc_list 2 条"数成 3。
        for scan_dir in scan_dirs:
            dir_listed = 0
            dir_files = 0
            for fn in sorted(os.listdir(scan_dir)):
                if fn.endswith("tc_list.svh"):
                    body = read(os.path.join(scan_dir, fn))
                    dir_listed += len(set(re.findall(
                        r"CASE-[A-Za-z0-9_]+-\d{3}(?:-\d+)?", body)))
                elif fn.endswith("_test.sv"):
                    dir_files += 1
            listed += dir_listed
            files += dir_files
        total += (listed or files)
    return total


def scan(root, name, stop, state, base):
    findings = []
    platforms = _platforms(base)
    if not platforms:
        return [finding("T0", "testbench/", "没有 UVM 平台")]
    # 只对基础用例对账（方案 §2.2）：backlog 用例不阻断 V10。
    planned = case_catalog.basic_case_ids(base, name)
    for dut in platforms:
        tc_dir = "testbench/%s/tc/" % dut
        # 迭代增量目录 tc/it/ 不算基础实现（基础用例不能藏进迭代目录冒充
        # 基础实现）；迭代实现的核对归 V13/V14 的迭代回归。
        files = [fn for fn in files_under(base, tc_dir.rstrip("/"))
                 if not fn.startswith(tc_dir + "it/")]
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
