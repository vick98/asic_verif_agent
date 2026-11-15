# 作者：vick
# 邮箱：ykun@yk9811.com

"""随机约束闸门（VR0–VR7）：输入/确认、代码锚点、对账、seed 纪律。"""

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
        findings.extend(_scan_input(base, name, state))
    if sid == 6:
        findings.extend(_scan_code(base, name))
    return findings


def _decisions(state):
    out = []
    for rows in (state.get("decisions") or {}).values():
        for row in rows:
            if not row.get("withdrawn"):
                out.append(row)
    return out


def _scan_input(base, name, state):
    rel = "vplan_doc/%s_rand_input.md" % name
    text = read_rel(base, rel)
    findings = []
    if not text:
        return [finding("VR0", rel, "缺少随机约束输入 %s" % rel)]
    for chapter in ("随机化对象", "配置参数", "约束清单", "非法组合", "种子策略", "确认与裁决"):
        if chapter not in text:
            findings.append(finding("VR0", rel, "缺章节：%s" % chapter))
    # 非法组合：要么有表且非空，要么紧随章后整句写“无（非法组合）”——
    # 后文 80 字内出现任意“无”字不再算声明（去豁口）。
    combo_headers, combo_rows = table_by_header(text, "非法组合") or ([], [])
    segment = text.split("非法组合", 1)[1] if "非法组合" in text else ""
    declared_no_combo = "无非法组合" in text or bool(NO_COMBO.search(segment[:400]))
    if not combo_rows and "非法组合" in text and not declared_no_combo:
        findings.append(finding("VR6", rel, "非法组合表为空，且未明确写“无非法组合”"))
    # 确认：确认表每行要有 D 号或 defer；文本里出现的 D 号必须已入库
    # 确认动作：至少一条有效决定（由 constraint_confirm 动作写入）
    if not any("随机约束" in str(row.get("content") or "") or "约束" in str(row.get("content") or "")
               for row in _decisions(state)):
        findings.append(finding("VR7", rel, "缺随机约束确认记录（constraint_confirm 点选入库）"))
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
