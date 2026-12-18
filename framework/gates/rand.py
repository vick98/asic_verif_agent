# 作者：vick
# 邮箱：ykun@yk9811.com

"""随机约束闸门（VR1–VR5）：公共约束实现与 VPLAN 对账、代码锚点、seed 纪律。

verification-flow-rework（方案 §6.2/§8.1）：约束输入与确认前移到 VPLAN（行 2，
由 vplan 闸门查 AC/HC 清单与 constraint_confirm 裁决）；本闸门在行 5 检查公共
约束实现——rand_spec 与代码双向对账之外，还必须与 VPLAN 的约束清单双向对账
（代码里的 R-ID 都要在 VPLAN 登记；用例只允许追加/收窄，不得绕过公共合法域）。"""

import os
import re

from framework.gates.common import (
    cell, column, files_under, finding, read, read_rel, table_by_header,
)

RAND_ID = re.compile(r"//\s*RAND-ID\s*:\s*(R\d{3})")
CONSTRAINT = re.compile(r"\bconstraint\s+\w+", re.M)
RANDOMIZE = re.compile(r"\.randomize\s*\(")
# 直接调系统随机函数（不经 constraint）才是违例；\ 开头是转义标识符，不算。
BUILTIN_RANDOM = re.compile(r"\$random|\$urandom|\$srandom")
# “无非法组合”只认整句声明：整段里的“无法”“无覆盖”这类字样不算数。
NO_COMBO = re.compile(r"(?m)^\s*(无非法组合|无)\s*[。．.，,；;：:]?\s*$")


def _rand_ids(text):
    return set(RAND_ID.findall(text))


def scan(root, name, stop, state, base):
    sid = int(stop["id"])
    findings = []
    if sid == 5:
        # 行 5（公共随机约束实现）：实现与 VPLAN 约束清单双向对账。
        findings.extend(_scan_code(base, name))
        findings.extend(_scan_vplan_reconciliation(base, name))
    return findings


def _decisions(state):
    out = []
    for rows in (state.get("decisions") or {}).values():
        for row in rows:
            if not row.get("withdrawn"):
                out.append(row)
    return out


def _scan_vplan_reconciliation(base, name):
    """公共约束 ↔ VPLAN 约束清单双向对账（方案 §6.2 约束前移）。

    rand_spec 与 rand/ 代码里的 R-ID 都要在 VPLAN 的约束清单（AC/HC 表或正文
    R-ID 引用）登记——代码自造公共约束等于绕过 V2 的确认，直接违例。
    """
    rel = "vplan_doc/%s_rand_spec.md" % name
    text = read_rel(base, rel)
    findings = []
    if not text:
        return findings
    vplan_text = read_rel(base, "vplan_doc/%s_vplan.md" % name)
    if not vplan_text:
        findings.append(finding("VR2", "vplan_doc/%s_vplan.md" % name,
                                "缺 VPLAN：公共约束没有上游事实源，无法对账"))
        return findings
    vplan_ids = set(re.findall(r"\bR\d{3}\b", vplan_text))
    spec_ids = set(re.findall(r"\bR\d{3}\b", text))
    for rid in sorted(spec_ids - vplan_ids):
        findings.append(finding("VR2", rel,
                                "公共约束 %s 未在 VPLAN 约束清单登记（约束前移：先在行 2 定义，再在行 5 实现）"
                                % rid))
    return findings


def _scan_code(base, name):
    rel = "vplan_doc/%s_rand_spec.md" % name
    text = read_rel(base, rel)
    findings = []
    if not text:
        return [finding("VR1", rel, "缺少随机约束说明 %s" % rel)]
    code_files = [fn for fn in files_under(base, "testbench")
                  if "/rand/" in fn and fn.endswith((".svh", ".sv", ".v"))]
    if not code_files:
        findings.append(finding("VR1", "testbench/", "没有 testbench/<dut>/rand/ 约束代码"))
        return findings
    doc_ids = set(re.findall(r"R\d{3}", text))
    code_ids = set()
    anchored = set()
    for rel_code in code_files:
        code = read(os.path.join(base, rel_code))
        code_ids |= {item for item in re.findall(r"\bR\d{3}\b", code)}
        anchored |= _rand_ids(code)
        if BUILTIN_RANDOM.search(code):
            findings.append(finding("VR5", rel_code, "约束代码里出现 $random/$urandom/$srandom；随机化应走 rand/constraint",
                                    level="hint"))
        for match in RANDOMIZE.finditer(code):
            line_start = code.rfind("\n", 0, match.start()) + 1
            line = code[line_start:code.find("\n", match.start())]
            if "if" not in line and "void'" not in line and "assert" not in line:
                findings.append(finding("VR3", rel_code, "randomize() 返回值未检查：%s" % line.strip()[:60]))
    for rid in sorted(code_ids - anchored):
        findings.append(finding("VR1", "testbench/", "代码里的约束 %s 没有 // RAND-ID 锚点" % rid))
    for rid in sorted(doc_ids - code_ids):
        findings.append(finding("VR2", rel, "说明文档里的 %s 在代码中不存在" % rid))
    for rid in sorted(code_ids - doc_ids):
        findings.append(finding("VR2", rel, "代码里的约束 %s 未在说明文档登记" % rid))
    # 对账表双向
    headers, rows = table_by_header(text, "R-ID", "代码符号")
    if not headers:
        findings.append(finding("VR4", rel, "缺对账表（R-ID/代码符号/输入表行/来源/覆盖 bin/状态）"))
    else:
        idx = column(headers, "R-ID")
        idx_symbol = column(headers, "代码符号")
        for row in rows:
            rid = cell(row, idx)
            symbol = cell(row, idx_symbol)
            if rid and symbol and rid not in symbol:
                findings.append(finding("VR4", rel, "%s 的代码符号列未指向同 ID 的代码锚点：%s" % (rid, symbol)))
    if re.search(r"ntb_random_seed\s*=\s*\d+|\+SEED=\d+", text):
        findings.append(finding("VR5", rel, "说明文档写死了 seed"))
    return findings
