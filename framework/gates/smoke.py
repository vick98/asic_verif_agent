# 作者：vick
# 邮箱：ykun@yk9811.com

"""冒烟准入闸门（SM1–SM5）：冒烟集严格等于全部基础用例。

verification-flow-rework（方案 §4 V12）：不再检查"冒烟子集"，改为精确对账——
基础用例目录（case catalog basic 层级）↔ 基础 tc_list 双向一致，全部基础 CASE×seed
PASS（全量口径由 profile_run 的 smoke 场景枚举保证），无缺跑、无替代；基础用例
文件集（scope.case_set）变化后旧冒烟证据失效。非基础用例出现在基础 tc_list 即
违例（替代冒烟）；迭代用例有自己的 tc/it/tc_list，不参与冒烟对账。
"""

from framework.engine.runs import case_set_digest, is_full_stage
from framework.gates import case_catalog
from framework.gates.common import finding, read, read_rel


CASE_ID = r"CASE-[A-Za-z0-9_]+-\d{3}(?:-\d+)?"


def _latest(state, scenario):
    for run in reversed(state.get("runs") or []):
        if run.get("capability") != "sim":
            continue
        scope = run.get("scope") or {}
        if scope.get("scenario") != scenario:
            continue
        # 单用例（--tc）运行不能冒充冒烟/全量证据。
        if scope.get("tc"):
            continue
        # 轻运行档不作冒烟/全量证据（口径见 rules/sim.md）。
        if not is_full_stage(run):
            continue
        return run
    return None


def _basic_listed(base, dut):
    """基础 tc_list（tc/ 根，不含 tc/it/）里登记的 CASE-ID 集合。"""
    import os
    import re
    listed = set()
    tc_dir = os.path.join(base, "testbench", dut, "tc")
    if not os.path.isdir(tc_dir):
        return listed
    for fn in sorted(os.listdir(tc_dir)):
        if fn.endswith("tc_list.svh"):
            listed |= set(re.findall(CASE_ID, read(os.path.join(tc_dir, fn))))
    return listed


def scan(root, name, stop, state, base):
    rel = "evidence/%s_smoke_report.md" % name
    text = read_rel(base, rel)
    findings = []
    if not text:
        return [finding("SM1", rel, "缺少冒烟报告 %s" % rel)]
    if "冒烟子集" not in text and "基础用例集" not in text:
        findings.append(finding("SM1", rel, "缺基础用例集（冒烟集）登记"))
    if "骨架未填写" in text or "TODO" in text:
        findings.append(finding("SM2", rel, "报告仍有骨架/占位标记"))
    if state.get("items"):
        findings.append(finding("SM3", rel, "存在在途调试事项：%s"
                                % "、".join(item.get("id", "") for item in state["items"])))
    run = _latest(state, "smoke")
    if not run:
        # 缺运行记录必须阻断：冒烟报告是手写产物，运行记录才是证据本体。
        findings.append(finding("SM1", rel, "缺 scenario=smoke 的运行记录"))
        return findings
    if run.get("status") != "pass":
        findings.append(finding("SM1", rel, "最近一次冒烟运行不是 pass（%s）" % run.get("status")))
    checks = run.get("checks") or {}
    if not checks.get("full_regression"):
        findings.append(finding("SM1", rel,
                                "冒烟运行未达全量口径（checks.full_regression 缺失；"
                                "冒烟集 = 全部基础 CASE×seed）"))
    # 基础用例文件集摘要：目录/tc_list/基础 test 变更后旧冒烟证据失效。
    scope = run.get("scope") or {}
    current = case_set_digest(root, name, include_it=False)
    if scope.get("case_set") != current:
        findings.append(finding("SM1", rel, "基础用例集已变更（scope.case_set 与当前不一致），需重跑冒烟"))
    # 精确对账：冒烟集 = 全部基础用例（目录 ↔ 基础 tc_list 双向，不允许替代）。
    from framework.engine.runtime import _dut_name
    dut = _dut_name(root, name)
    basic = case_catalog.basic_case_ids(base, name)
    listed = _basic_listed(base, dut)
    missing = sorted(basic - listed)
    if basic and missing:
        findings.append(finding("SM5", rel, "基础用例未登记进基础 tc_list（冒烟会漏跑）：%s"
                                % "、".join(missing)))
    extra = sorted(listed - basic)
    if extra:
        findings.append(finding("SM5", rel, "基础 tc_list 里有非基础用例（冒烟集必须严格等于基础用例集）：%s"
                                % "、".join(extra)))
    if not basic:
        findings.append(finding("SM5", rel,
                                "基础用例集为空：缺 %s 或目录里没有任何 basic 用例"
                                % case_catalog.catalog_path(name)))
    return findings
