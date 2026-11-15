# 作者：vick
# 邮箱：ykun@yk9811.com

"""网表仿真闸门（GLS1–GLS6）。

GLS 豁免口径：正文必须引用已入库、未撤回、方向/数值类的裁决号（与动作表
`gls_exemption` 的 decision_id 前提同口径）；只在字面上出现 "D" 或引用了
不存在的/已撤回的/记录类裁决号，都不构成豁免。
"""

from framework.gates.common import cited_directional, finding, read_rel


def _latest_gls(state):
    for run in reversed(state.get("runs") or []):
        if run.get("capability") != "sim":
            continue
        if (run.get("scope") or {}).get("scenario") != "gls":
            continue
        return run
    return None


def scan(root, name, stop, state, base):
    rel = "evidence/%s_gls_report.md" % name
    text = read_rel(base, rel)
    findings = []
    if not text:
        return [finding("GLS0", rel, "缺少 GLS 报告 %s" % rel)]
    plan = read_rel(base, "regress_doc/%s_gls_plan.md" % name)
    if not plan:
        findings.append(finding("GLS1", "regress_doc/%s_gls_plan.md" % name, "缺少 GLS 计划"))
    else:
        for word in ("网表", "SDF", "零延迟", "X", "DFT"):
            if word not in plan:
                findings.append(finding("GLS1", "regress_doc/%s_gls_plan.md" % name, "GLS 计划缺“%s”" % word))
    run = _latest_gls(state)
    if not run:
        # 缺运行记录必须阻断：手写 GLS 报告不能替代一次真实网表仿真。
        findings.append(finding("GLS2", rel, "缺 scenario=gls 的网表仿真运行记录"))
        return findings
    scope = run.get("scope") or {}
    if not scope.get("netlist"):
        findings.append(finding("GLS1", rel, "GLS 运行记录未绑定网表"))
    if not scope.get("sdf") and "SDF" not in text:
        findings.append(finding("GLS3", rel, "SDF 档缺失或未说明"))
    if run.get("status") != "pass":
        # 有有效裁决号豁免才接受：正文引用的 D 号必须存在、未撤回、方向/数值类
        # （与动作表 gls_exemption 的 decision_id 口径一致）。
        # TODO(豁免语义)：还应核对裁决正文指向本次违例（逐条违例、网表/SDF 场景），
        # 当前只验证裁决号本身有效。
        if not cited_directional(text, state):
            findings.append(finding("GLS3", rel, "GLS 未通过且正文未引用有效裁决号"
                                    "（存在、未撤回、方向/数值类；%s）" % run.get("status")))
    checks = run.get("checks") or {}
    if checks.get("timing_violations"):
        findings.append(finding("GLS3", rel, "SDF 时序违例 %s 条未解释" % checks["timing_violations"]))
    if "X" not in text and "notifier" not in text.lower():
        findings.append(finding("GLS5", rel, "缺 X/notifier 汇总"))
    if "scan" not in text.lower() and "DFT" not in text:
        findings.append(finding("GLS6", rel, "缺 DFT/scan 旁路说明"))
    return findings
