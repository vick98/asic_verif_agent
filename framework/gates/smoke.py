# 作者：vick
# 邮箱：ykun@yk9811.com

"""冒烟准入闸门（SM1–SM4）。"""

from framework.engine.runs import is_full_stage
from framework.gates.common import finding, read_rel


def _latest(state, scenario):
    for run in reversed(state.get("runs") or []):
        if run.get("capability") != "sim":
            continue
        if (run.get("scope") or {}).get("scenario") != scenario:
            continue
        # 轻运行档不作冒烟/全量证据（口径见 rules/sim.md）。
        if not is_full_stage(run):
            continue
        return run
    return None


def scan(root, name, stop, state, base):
    rel = "evidence/%s_smoke_report.md" % name
    text = read_rel(base, rel)
    findings = []
    if not text:
        return [finding("SM1", rel, "缺少冒烟报告 %s" % rel)]
    if "冒烟子集" not in text:
        findings.append(finding("SM1", rel, "缺冒烟子集登记"))
    if "骨架未填写" in text or "TODO" in text:
        findings.append(finding("SM2", rel, "报告仍有骨架/占位标记"))
    if state.get("items"):
        findings.append(finding("SM3", rel, "存在在途调试事项：%s"
                                % "、".join(item.get("id", "") for item in state["items"])))
    run = _latest(state, "smoke")
    if not run:
        # 缺运行记录必须阻断：冒烟报告是手写产物，运行记录才是证据本体。
        findings.append(finding("SM1", rel, "缺 scenario=smoke 的运行记录"))
    elif run.get("status") != "pass":
        findings.append(finding("SM1", rel, "最近一次冒烟运行不是 pass（%s）" % run.get("status")))
    return findings
