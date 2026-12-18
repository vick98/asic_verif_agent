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
    """cov_map 三类仓（feature/parameter/cross，方案 §11.3）的全部条目。

    每条带回所属类别（kind）；groups 区（covergroup 仓）条目也参与 bin 对账，
    但不要求 cov_id（它们是模型组织单位，不是覆盖项仓）。
    """
    items = []
    if isinstance(data, dict):
        for key, kind in (("features", "feature"), ("parameters", "parameter"),
                          ("crosses", "cross"), ("bins", "feature"),
                          ("coverage", "feature"), ("groups", "")):
            value = data.get(key)
            if isinstance(value, list):
                for item in value:
                    if isinstance(item, dict):
                        entry = dict(item)
                        entry.setdefault("_kind", kind or str(item.get("kind") or ""))
                        items.append(entry)
    return items


def _catalog_bins(base, name):
    """用例目录/用例规划里引用的覆盖 bin（cov_map↔case catalog 对账用）。"""
    import os
    import yaml
    used = set()
    catalog = os.path.join(base, "vplan_doc", "%s_case_catalog_base.yaml" % name)
    if os.path.isfile(catalog):
        try:
            with open(catalog, encoding="utf-8") as fh:
                data = yaml.safe_load(fh) or {}
        except (OSError, UnicodeDecodeError, yaml.YAMLError):
            data = {}
        entries = data.get("cases") if isinstance(data, dict) else data
        for item in entries or []:
            if isinstance(item, dict) and item.get("bin"):
                used.add(str(item["bin"]))
    plan = read_rel(base, "vplan_doc/%s_case_plan.md" % name)
    for line in plan.splitlines():
        s = line.strip()
        if s.startswith("|") and "cg_" in s:
            for token in s.split("|"):
                token = token.strip()
                if token.startswith("cg_"):
                    used.add(token)
    return used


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
    registered_bins = set()
    for item in items:
        # 三类仓条目必须有稳定 COV-ID（cov_id）——最终准出按登记 bin 逐项判，
        # 没有稳定 ID 就无法逐 bin 归因/豁免（方案 §11.3）。
        if item.get("_kind") and not str(item.get("cov_id") or "").strip():
            findings.append(finding("CP5", "cov_doc/cov_map.yaml",
                                    "%s 仓条目缺稳定 COV-ID（cov_id）：%s"
                                    % (item.get("_kind"), str(item.get("feature") or item.get("name") or "?"))))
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
                    registered_bins.add(str(bin_name))
                    if str(bin_name) not in text:
                        findings.append(finding("CP4", rel, "bin %s 未出现在覆盖率计划" % bin_name))
    # cov_map ↔ case catalog：用例引用的覆盖 bin 必须在 cov_map 登记。
    orphan = sorted(_catalog_bins(base, name) - registered_bins)
    if orphan:
        findings.append(finding("CP5", "cov_doc/cov_map.yaml",
                                "用例目录引用的覆盖 bin 未在 cov_map 登记：%s"
                                % "、".join(orphan[:8])))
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
