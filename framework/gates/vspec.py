# 作者：vick
# 邮箱：ykun@yk9811.com

"""验证环境架构闸门（VA1–VA5）：端口/环境归属/通过准则/配置轴/层次。"""

import json
import os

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
