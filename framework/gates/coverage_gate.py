# 作者：vick
# 邮箱：ykun@yk9811.com

"""覆盖率收集闸门（CC1–CC4 + COV 阈值）：代码四项 + 功能覆盖 + 绑定全量回归。

阈值与运行层（profile_run.judge）同口径：剖面 coverage_defaults 参与基准，
testbench/cov_gate.txt 只能上调，下调项要有规则号 COV、指向已入库裁决的豁免。
"""

import yaml

from framework.coverage import audit
from framework.engine.runs import latest_full_regression, run_inputs_digest
from framework.gates.common import finding, read_rel


def _profile():
    """当前剖面；剖面缺失/损坏时退回空（按框架默认阈值），不另外拦闸门。"""
    try:
        from framework.profile_run import load_profile
        return load_profile()
    except (OSError, ValueError, AttributeError, yaml.YAMLError):
        return {}


def _latest(state, capability):
    for run in reversed(state.get("runs") or []):
        if run.get("capability") == capability:
            return run
    return None


def scan(root, name, stop, state, base):
    rel = "evidence/%s_cov_report.md" % name
    text = read_rel(base, rel)
    findings = []
    if not text:
        return [finding("CC0", rel, "缺少覆盖率报告 %s" % rel)]
    run = _latest(state, "coverage")
    if not run:
        return [finding("CC4", rel, "缺覆盖率运行记录")]
    if run.get("status") != "pass":
        findings.append(finding("CC2", rel, "覆盖率运行不是 pass（%s）" % run.get("status")))
    sim = latest_full_regression(state)
    if not sim:
        findings.append(finding("CC4", rel, "缺全量回归记录，覆盖率无依据"))
    else:
        bound = (run.get("scope") or {}).get("based_on_sim") or ""
        if not bound:
            findings.append(finding("CC4", rel, "覆盖率记录未绑定全量回归（based_on_sim 为空）"))
        elif bound != sim.get("id"):
            findings.append(finding("CC4", rel, "覆盖率依据 %s，最近全量回归 %s，需重跑"
                                    % (bound, sim.get("id"))))
    if run.get("inputs_digest") != run_inputs_digest(root, name, run):
        findings.append(finding("CC4", rel, "覆盖率输入已变更，需重新收集与合并"))
    # 阈值：剖面 coverage_defaults 参与基准（与 profile_run.judge 同口径），
    # cov_gate.txt 的下调项要有指向有效裁决的豁免。
    live = {row.get("id") for rows in (state.get("decisions") or {}).values()
            for row in rows if not row.get("withdrawn")}
    waivers = [item for item in (state.get("waivers") or []) if item.get("decision") in live]
    limits, unwaived = audit(_profile(), sys_root=base, waivers=waivers)
    if unwaived:
        findings.append(finding("COV", rel, "覆盖率阈值下调但无豁免：%s"
                                % "；".join("%s=%s<默认%s" % item for item in unwaived)))
    checks = run.get("checks") or {}
    for key in ("line", "cond", "fsm", "tgl", "func"):
        if key not in checks:
            findings.append(finding("CC2", rel, "覆盖率记录缺 %s" % key))
            continue
        value = checks[key]
        if isinstance(value, str) and value.lower() == "na":
            continue
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            findings.append(finding("CC2", rel, "%s 值非法：%r" % (key, value)))
            continue
        if numeric < float(limits[key]):
            findings.append(finding("CC2", rel, "%s=%s 低于阈值 %s" % (key, value, limits[key])))
    # 功能覆盖
    func = checks.get("func")
    if func is None:
        findings.append(finding("CC1", rel, "覆盖率记录缺功能覆盖 func", level="hint"))
    elif isinstance(func, (int, float)) and float(func) < 100:
        findings.append(finding("CC1", rel, "功能覆盖 %s%% 未闭合；逐 bin 归因或豁免" % func))
    if "未覆盖归因" not in text:
        findings.append(finding("CC1", rel, "缺未覆盖归因章"))
    return findings
