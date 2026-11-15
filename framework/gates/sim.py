# 作者：vick
# 邮箱：ykun@yk9811.com

"""仿真运行闸门：最近一次对应场景的运行记录 pass、输入未变、全量口径成立。"""

from framework.engine.runs import is_full_stage, run_inputs_digest
from framework.gates.common import finding


def _latest(state, scenario):
    for run in reversed(state.get("runs") or []):
        if run.get("capability") != "sim":
            continue
        if (run.get("scope") or {}).get("scenario") != scenario:
            continue
        # 轻运行档（compile/elaborate/list）也记 R 号，但不作全量口径证据
        # （口径：轻运行档不作全量证据，见 rules/sim.md）。
        if not is_full_stage(run):
            continue
        return run
    return None


def _fresh(root, name, run):
    return run.get("inputs_digest") == run_inputs_digest(root, name, run)


def scan(root, name, stop, state, base):
    sid = int(stop["id"])
    findings = []
    if sid == 12:
        run = _latest(state, "smoke")
        if not run:
            # 缺运行记录必须阻断：手写报告不能替代一次真实的冒烟运行。
            findings.append(finding("SM1", "evidence/", "缺 scenario=smoke 的运行记录"))
            return findings
        if run.get("status") != "pass":
            findings.append(finding("SM1", "evidence/", "冒烟运行不是 pass（%s）" % run.get("status")))
        if not _fresh(root, name, run):
            findings.append(finding("SM1", "evidence/", "冒烟输入已变更，需重跑"))
        return findings
    if sid == 13:
        run = _latest(state, "sys")
        if not run:
            findings.append(finding("REG3", "evidence/", "缺 scenario=sys 的全量回归运行记录"))
            return findings
        if run.get("status") != "pass":
            findings.append(finding("REG3", "evidence/", "全量回归不是 pass（%s）" % run.get("status")))
        if not _fresh(root, name, run):
            findings.append(finding("REG3", "evidence/", "回归输入已变更，需重跑"))
        checks = run.get("checks") or {}
        if not checks.get("full_regression"):
            findings.append(finding("REG3", "evidence/", "用例数×seed 数未达全量"))
        return findings
    # sim 闸门只登记在停点 12/13（flow_model.yaml）；其他停点无仿真判据，返回空。
    return findings
