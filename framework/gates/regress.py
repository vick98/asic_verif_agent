# 作者：vick
# 邮箱：ykun@yk9811.com

"""回归与用例记录闸门（REG1–REG5 + sim 全量判据）。"""

import json
import os

from framework.engine.runs import is_full_stage
from framework.gates.common import finding, read_rel


def _latest_full_sim(state):
    for run in reversed(state.get("runs") or []):
        if run.get("capability") != "sim":
            continue
        scope = run.get("scope") or {}
        if scope.get("scenario") != "sys" or scope.get("tc"):
            continue
        # 轻运行档不作全量口径证据（口径见 rules/sim.md）。
        if not is_full_stage(run):
            continue
        return run
    return None


def _case_records(base):
    path = os.path.join(base, "cases")
    if not os.path.isdir(path):
        return []
    return [os.path.join(path, fn) for fn in sorted(os.listdir(path)) if fn.endswith(".json")]


def scan(root, name, stop, state, base):
    rel = "evidence/%s_regress_report.md" % name
    text = read_rel(base, rel)
    findings = []
    if not text:
        return [finding("REG0", rel, "缺少回归报告 %s" % rel)]
    plan = read_rel(base, "regress_doc/%s_regress_plan.md" % name)
    if not plan:
        findings.append(finding("REG4", "regress_doc/%s_regress_plan.md" % name, "缺少回归计划"))
    else:
        for word in ("种子策略", "波形与日志策略", "失败分诊与用例记录", "归档种子"):
            if word not in plan:
                findings.append(finding("REG4", "regress_doc/%s_regress_plan.md" % name,
                                        "回归计划缺“%s”" % word))
    run = _latest_full_sim(state)
    if not run:
        # 缺运行记录必须阻断：手写回归报告不能替代一次真实全量回归。
        findings.append(finding("REG3", rel, "缺 scenario=sys 的全量回归运行记录"))
        return findings
    if run.get("status") != "pass":
        findings.append(finding("REG3", rel, "全量回归不是 pass（%s）" % run.get("status")))
    checks = run.get("checks") or {}
    if not checks.get("full_regression"):
        findings.append(finding("REG3", rel, "用例数/seed 数未达全量（expected=%s observed=%s）"
                                % (checks.get("expected_results", "?"), checks.get("observed_cases", "?"))))
    for case in run.get("failures") or []:
        if not _case_records(base):
            findings.append(finding("REG1", rel, "失败用例 %s 缺 case record" % case.get("case", "?")))
            break
    if _case_records(base):
        for path in _case_records(base):
            try:
                with open(path, encoding="utf-8") as fh:
                    record = json.load(fh)
            except (OSError, ValueError):
                findings.append(finding("REG1", os.path.relpath(path, base), "case record 解析失败"))
                continue
            for key in ("test", "seed", "versions", "config", "first_error"):
                if not record.get(key):
                    findings.append(finding("REG1", os.path.relpath(path, base), "case record 缺 %s" % key))
    return findings
