# 作者：vick
# 邮箱：ykun@yk9811.com

"""验证签核闸门（SIGN1–SIGN7 + 最终准出）。

verification-flow-rework（方案 §9.3/§11.3）：签核只接受——无开放迭代；全部
active 用例已纳入最终回归（scope.final 且 case_set 与当前一致）；最终覆盖率
final 绑定最终回归；未闭合追溯与未豁免缺口照旧阻断。
"""

import re

from framework import flow
from framework.gates.common import (
    cell, cited_directional, column, finding, read_rel, table_by_header,
)
from framework.flow import DONE, PENDING, milestone_done_stops
from framework.state import stop_row
from framework.engine.runs import (
    case_set_digest, file_evidence, is_full_stage, latest_full_regression,
    run_inputs_digest,
)


def scan(root, name, stop, state, base):
    rel = "signoff/%s_verif_signoff.md" % name
    findings = []
    # SIGN3 前置停点 + 无在途事项/阻断
    milestone = milestone_done_stops()
    bad = []
    for dep in flow.depends_on(stop["id"]):
        row = stop_row(state, dep)
        if row["state"] == DONE:
            continue
        if row["state"] == PENDING and dep in milestone:
            continue
        bad.append(dep)
    if bad:
        findings.append(finding("SIGN2", rel, "前置停点未定稿：%s" % "、".join("行 %d" % d for d in bad)))
    if state.get("items"):
        findings.append(finding("SIGN3", rel, "存在在途调试事项"))
    # 开放迭代挡签核（方案 §11.3）：受控迭代必须先闭合（iteration close 留证据）。
    from framework.engine.iterations import open_iterations
    open_its = open_iterations(state)
    if open_its:
        findings.append(finding("SIGN3", rel, "存在开放迭代 %s：先闭合（iteration close --id …）再签核"
                                % "、".join(item.get("id", "") for item in open_its)))
    for problem in state.get("problems") or []:
        if problem.get("kind") == "阻断" and problem.get("open", True):
            findings.append(finding("SIGN3", rel, "存在未关闭阻断 %s" % problem.get("id")))
    # SIGN2 全量回归：场景、全量标志、输入新鲜度与工具/UVM 版本都必须明确。
    sim = latest_full_regression(state)
    if not sim or sim.get("status") != "pass":
        findings.append(finding("SIGN2", rel, "缺冻结版本全量回归 pass 记录"))
    else:
        checks = sim.get("checks") or {}
        if not checks.get("full_regression"):
            findings.append(finding("SIGN2", rel, "最新系统回归未声明 full_regression"))
        if sim.get("inputs_digest") != run_inputs_digest(root, name, sim):
            findings.append(finding("SIGN2", rel, "全量回归输入已变更，需重跑"))
        if not (sim.get("scope") or {}).get("final"):
            findings.append(finding("SIGN2", rel,
                                    "最终全量回归未带 final 标志（run sim --scenario sys --final 重跑）"))
        sim_case_set = (sim.get("scope") or {}).get("case_set")
        if not sim_case_set:
            findings.append(finding("SIGN2", rel,
                                    "最终回归未登记 active 用例集摘要（scope.case_set）"))
        elif sim_case_set != case_set_digest(root, name):
            findings.append(finding("SIGN2", rel,
                                    "最终回归的 active 用例集与当前不一致（新增用例后需重跑最终全量）"))
        if checks.get("assert_fail"):
            findings.append(finding("SIGN4", rel, "断言失败未清零：%s" % checks["assert_fail"]))
        versions = checks.get("tool_versions") or {}
        if not versions or not any("uvm" in str(key).lower() for key in versions):
            findings.append(finding("SIGN6", rel, "运行记录缺工具/UVM 版本，冻结五元组不齐"))
        recorded = sim.get("evidence") or {}
        current = file_evidence(root, name)
        for key, label in (("rtl_netlist", "RTL/网表"), ("tb", "TB"),
                           ("model", "refm/C 模型"), ("golden", "golden/数据")):
            if not recorded.get(key):
                findings.append(finding("SIGN2", rel, "全量回归未登记%s摘要" % label))
            elif recorded.get(key) != current[key]:
                findings.append(finding("SIGN2", rel, "%s摘要与冻结版本不一致" % label))
    # SIGN5 GLS 结论：有 GLS 运行且失败时必须有 D 号豁免
    for run in reversed(state.get("runs") or []):
        if run.get("capability") != "sim":
            continue
        if (run.get("scope") or {}).get("scenario") != "gls":
            continue
        if run.get("status") != "pass":
            # 豁免口径同 gatelevel.GL3/SIGN 模板：正文引用的裁决号必须存在、未撤回、
            # 方向/数值类（与动作表 gls_exemption 的 decision_id 口径一致）。
            # TODO(豁免语义)：还应核对裁决正文指向本次违例，当前只验证裁决号有效。
            text = read_rel(base, "evidence/%s_gls_report.md" % name)
            if not cited_directional(text, state):
                findings.append(finding("SIGN5", rel, "GLS 未通过且报告未引用有效裁决号"
                                        "（存在、未撤回、方向/数值类）"))
        break
    # 最终覆盖率（方案 §9.3）：最新覆盖率运行必须 final 且绑定最终全量回归；
    # 逐 bin/阈值准出判据在 V14 的 coverage 闸门（coverage_mode: final），
    # 这里只把"拿中间收集冒充最终覆盖率"挡在签核外。
    cov = None
    for run in reversed(state.get("runs") or []):
        if run.get("capability") == "coverage":
            cov = run
            break
    final_sim = None
    for run in reversed(state.get("runs") or []):
        scope = run.get("scope") or {}
        if (run.get("capability") == "sim" and scope.get("scenario") == "sys"
                and not scope.get("tc") and is_full_stage(run) and scope.get("final")):
            final_sim = run
            break
    if cov is None or cov.get("status") != "pass":
        findings.append(finding("SIGN2", rel, "缺最终覆盖率 pass 运行记录"))
    elif not (cov.get("scope") or {}).get("final"):
        findings.append(finding("SIGN2", rel,
                                "覆盖率运行未带 final 标志（run coverage --final 重跑）"))
    elif final_sim and (cov.get("scope") or {}).get("based_on_sim") != (final_sim.get("id") or ""):
        findings.append(finding("SIGN2", rel,
                                "最终覆盖率依据 %s，最终全量回归 %s，需重跑"
                                % ((cov.get("scope") or {}).get("based_on_sim") or "（空）",
                                   (final_sim.get("id") or ""))))
    # SIGN7 豁免
    for waiver in state.get("waivers") or []:
        if not waiver.get("decision"):
            findings.append(finding("SIGN7", rel, "豁免未引用裁决号"))
    # SIGN1 vplan 闭合：VP-ID 出现不等于闭合，逐行检查状态与豁免授权。
    vplan = read_rel(base, "vplan_doc/%s_vplan.md" % name)
    matrix_rel = "vplan_doc/%s_trace_matrix.md" % name
    matrix = read_rel(base, matrix_rel)
    headers, rows = table_by_header(matrix, "功能点", "来源")
    status_at = column(headers, "状态") if headers else -1
    point_at = column(headers, "功能点") if headers else -1
    matrix_rows = {}
    for row in rows:
        pid = cell(row, point_at)
        if pid:
            matrix_rows[pid] = row
    for pid in sorted(set(re.findall(r"VP-[A-Za-z0-9_]+-\d{3}", vplan))):
        row = matrix_rows.get(pid)
        if row is None:
            findings.append(finding("SIGN1", matrix_rel, "功能点 %s 未出现在追溯矩阵" % pid))
            continue
        case_at = column(headers, "用例", "测试要点") if headers else -1
        if case_at >= 0 and not cell(row, case_at):
            findings.append(finding("SIGN1", matrix_rel,
                                    "功能点 %s 没有用例（最终口径：基础 + 迭代都要有）" % pid))
        status = cell(row, status_at)
        if "豁免" in status:
            if not cited_directional(" ".join(row), state):
                findings.append(finding("SIGN1", matrix_rel, "功能点 %s 豁免未引用有效方向/数值裁决" % pid))
        elif "闭合" not in status or "缺口" in status:
            findings.append(finding("SIGN1", matrix_rel, "功能点 %s 未闭合（状态：%s）" % (pid, status or "空")))
    # 最终用例闭合：全量 VC1（每个功能点有用例）+ 高风险三视角 VC6（方案 §2.2：
    # 这两条是最终准出判据，不在 V3 挡 backlog）。
    from framework.gates.vplan import final_case_findings
    findings.extend(final_case_findings(base, name, state))
    # SIGN6 记录引用
    text = read_rel(base, rel)
    if text and not re.search(r"R\d{3,}", text):
        findings.append(finding("SIGN6", rel, "签核记录未引用运行记录号"))
    return findings
