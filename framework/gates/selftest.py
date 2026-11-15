# 作者：vick
# 邮箱：ykun@yk9811.com

"""平台自测闸门（ST1–ST6）：stub 冒烟、注错、确定性、交叉核对、报告完整。"""

from framework.engine.runs import run_inputs_digest
from framework.gates.common import (
    cell, column, finding, read_rel, table_by_header,
)

REQUIRED_ST = ("ST-01", "ST-02", "ST-03", "ST-04", "ST-05", "ST-07", "ST-08")


def _latest(state, capability):
    for run in reversed(state.get("runs") or []):
        if run.get("capability") == "sim" and (run.get("scope") or {}).get("scenario") == "selftest":
            # 轻运行档（compile/elaborate/list）不算 stub 冒烟证据
            # （口径：轻运行档不算 stub 冒烟证据，见 rules/sim.md）。
            if not is_full_stage(run):
                continue
            return run
    return None


def scan(root, name, stop, state, base):
    rel = "evidence/%s_tb_selftest.md" % name
    text = read_rel(base, rel)
    findings = []
    if not text:
        return [finding("ST5", rel, "缺少平台自测报告 %s" % rel)]
    headers, rows = table_by_header(text, "ST-ID", "类别")
    if not headers:
        return [finding("ST5", rel, "缺方法矩阵（ST-ID/类别/期望/实际/运行记录/结论）")]
    idx = {
        "id": column(headers, "ST-ID"),
        "expect": column(headers, "期望"),
        "actual": column(headers, "实际"),
        "run": column(headers, "运行记录"),
        "conclusion": column(headers, "结论"),
    }
    got = {}
    for row in rows:
        sid = cell(row, idx["id"])
        if sid:
            got[sid] = row
    for sid in REQUIRED_ST:
        if sid not in got:
            findings.append(finding("ST1", rel, "方法矩阵缺 %s" % sid))
    # ST-04 注错必须被捕获
    mutant = got.get("ST-04")
    if mutant:
        actual = cell(mutant, idx["actual"]).lower()
        conclusion = cell(mutant, idx["conclusion"]).lower()
        if "fail" not in actual and "失败" not in actual and "捕获" not in actual and "fail" not in conclusion:
            findings.append(finding("ST3", rel, "注错（ST-04）实际结果未体现被捕获（FAIL/捕获）"))
    # ST-07 确定性
    deterministic = got.get("ST-07")
    if deterministic and not any(word in cell(deterministic, idx["conclusion"]) for word in ("一致", "通过", "PASS")):
        findings.append(finding("ST4", rel, "同 seed 确定性结论未写明一致"))
    # 运行记录
    run = _latest(state, "selftest")
    if not run:
        # 缺运行记录必须阻断：方法矩阵手写不算数，stub 冒烟要有真实运行。
        findings.append(finding("ST2", rel, "缺 selftest 运行记录（编译/stub 冒烟）"))
    elif run.get("status") != "pass":
        findings.append(finding("ST2", rel, "最近一次 selftest 运行记录不是 pass（%s）" % run.get("status")))
    elif run.get("inputs_digest") != run_inputs_digest(root, name, run):
        findings.append(finding("ST2", rel, "selftest 输入已变更，需重跑平台自测"))
    return findings
