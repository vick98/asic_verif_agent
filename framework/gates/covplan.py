# 作者：vick
# 邮箱：ykun@yk9811.com

"""覆盖率计划闸门（CP1–CP4）。"""

import os
import re

import yaml

from framework.gates.common import cited_decisions, files_under, finding, read_rel


def _vplan_ids(base, name):
    text = read_rel(base, "vplan_doc/%s_vplan.md" % name)
    return set(re.findall(r"VP-[A-Za-z0-9_]+-\d{3}", text))


def _cov_map(base):
    path = os.path.join(base, "cov_doc", "cov_map.yaml")
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            return yaml.safe_load(fh)
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return {}


def _bins(data):
    """从 cov_map 的结构里取出所有 bin 名与所属功能点。"""
    items = []
    if isinstance(data, dict):
        for key in ("features", "bins", "coverage"):
            value = data.get(key)
            if isinstance(value, list):
                for item in value:
                    if isinstance(item, dict):
                        items.append(item)
    return items


def scan(root, name, stop, state, base):
    rel = "cov_doc/%s_cov_plan.md" % name
    text = read_rel(base, rel)
    findings = []
    if not text:
        return [finding("CP0", rel, "缺少覆盖率计划 %s" % rel)]
    data = _cov_map(base)
    if data is None:
        findings.append(finding("CP1", "cov_doc/cov_map.yaml", "缺 cov_map.yaml（功能点→bin 机器源）"))
        return findings
    items = _bins(data)
    mapped = set()
    for item in items:
        for key in ("feature", "vp", "功能点", "功能点ID"):
            vp = str(item.get(key) or "")
            if vp:
                mapped.add(vp)
        for key in ("bins", "bin", "coverpoints"):
            value = item.get(key)
            if isinstance(value, str):
                value = [value]
            if value:
                for bin_name in value:
                    if str(bin_name) not in text:
                        findings.append(finding("CP4", rel, "bin %s 未出现在覆盖率计划" % bin_name))
    for pid in sorted(_vplan_ids(base, name)):
        if pid not in mapped and pid not in text:
            findings.append(finding("CP1", rel, "功能点 %s 没有覆盖 bin" % pid))
    cov_files = [fn for fn in files_under(base, "testbench") if "/cov/" in fn and fn.endswith((".svh", ".sv", ".v"))]
    if not cov_files:
        findings.append(finding("CP2", "testbench/", "没有覆盖率模型 cov/"))
    for fn in cov_files:
        body = read_rel(base, fn)
        if "TB_COV_EN" not in body and "COV_EN" not in body:
            findings.append(finding("CP2", fn, "covergroup 未用 TB_COV_EN 宏隔离"))
    # CP3：目标不低于框架默认（无有效裁决号时）。下调依据 = 本行引用了存在且未撤回的
    # 裁决 id；正文含 "D"（如 "DUT"）不构成引用。
    for line in text.splitlines():
        match = re.search(r"(line|cond|fsm|tgl)\s*[:：=]\s*(\d+)", line, re.I)
        if not match:
            continue
        key, value = match.group(1).lower(), int(match.group(2))
        default = {"line": 80, "cond": 70, "fsm": 80, "tgl": 60}[key]
        if value < default and not cited_decisions(line, state):
            findings.append(finding("CP3", rel, "%s 目标 %d 低于默认 %d 且未引用有效裁决号"
                                    % (key, value, default)))
    return findings
