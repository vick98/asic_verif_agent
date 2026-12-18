# 作者：vick
# 邮箱：ykun@yk9811.com

"""仿真运行闸门：按停点语义模式取证据（sim_mode，不按停点号分支）。

- basic_smoke：最近 scenario=smoke 的全量口径运行 pass、输入未变、基础用例集
  摘要（scope.case_set）与当前一致；
- iteration：最近 scenario=sys 的全量口径运行 pass、输入未变、active 用例集摘要
  与当前一致（方案 §9.2：新增 active 用例后旧全量不再算当前全量）、绑定迭代
  scope.iteration；final 标志只由签核闸门（SIGN）核对。
"""

from framework.engine.runs import case_set_digest, is_full_stage, run_inputs_digest
from framework.gates.common import finding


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
        # 轻运行档（compile/elaborate/list）也记 R 号，但不作全量口径证据
        # （口径：轻运行档不作全量证据，见 rules/sim.md）。
        if not is_full_stage(run):
            continue
        return run
    return None


def _fresh(root, name, run):
    return run.get("inputs_digest") == run_inputs_digest(root, name, run)


def scan(root, name, stop, state, base):
    mode = str(stop.get("sim_mode") or "")
    findings = []
    if mode == "basic_smoke":
        run = _latest(state, "smoke")
        if not run:
            # 缺运行记录必须阻断：手写报告不能替代一次真实的冒烟运行。
            findings.append(finding("SM1", "evidence/", "缺 scenario=smoke 的运行记录"))
            return findings
        if run.get("status") != "pass":
            findings.append(finding("SM1", "evidence/", "冒烟运行不是 pass（%s）" % run.get("status")))
        if not (run.get("checks") or {}).get("full_regression"):
            findings.append(finding("SM1", "evidence/",
                                    "冒烟运行未达全量口径（checks.full_regression 缺失；"
                                    "冒烟集 = 全部基础 CASE×seed）"))
        if not _fresh(root, name, run):
            findings.append(finding("SM1", "evidence/", "冒烟输入已变更，需重跑"))
        if (run.get("scope") or {}).get("case_set") != case_set_digest(root, name, include_it=False):
            findings.append(finding("SM1", "evidence/",
                                    "基础用例集已变更，冒烟证据失效，需重跑"))
        return findings
    if mode == "iteration":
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
        if (run.get("scope") or {}).get("case_set") != case_set_digest(root, name):
            findings.append(finding("REG3", "evidence/",
                                    "active 用例集已变更（新增/修改用例后），旧全量不再算当前全量，需重跑"))
        iterations = [str(item.get("id") or "")
                      for item in state.get("iterations") or []]
        bound = str((run.get("scope") or {}).get("iteration") or "")
        if iterations and bound not in iterations:
            findings.append(finding(
                "REG3", "evidence/",
                "迭代回归未绑定已登记迭代（scope.iteration=%r；登记迭代：%s；"
                "用 run --iteration <IT 号> 登记后重跑）" % (bound, "、".join(iterations))))
        findings.extend(_plateau_check(state))
        return findings


def _plateau_check(state):
    """V13 阶段退出判据（方案 §9.4）：进阶瓶颈，数值项目化配置。

    - `thresholds.advanced_plateau_rounds` 必须为正整数；**未配置时不选默认值**，
      V13 保持进行中并给出需项目裁决的明确原因；
    - 只统计已严格闭合的 advanced IT（闭合时已验真回归/覆盖率与 case_set）；
    - 最近 N 轮 hits 均为空、闭合证据齐，且无任何开放迭代（enhanced/directed
      也要在 V13 收口前闭合），才允许 V13 完成。
    """
    findings = []
    thresholds = state.get("thresholds") or {}
    raw = thresholds.get("advanced_plateau_rounds")
    if raw is None or str(raw).strip() == "":
        return [finding("REG3", "evidence/",
                        "V13 退出条件未配置：进阶瓶颈判据需项目数值裁决入库 "
                        "thresholds.advanced_plateau_rounds（连续 N 轮无新增有效命中）；"
                        "未配置前 V13 保持进行中")]
    try:
        rounds = int(raw)
    except (TypeError, ValueError):
        rounds = -1
    if rounds <= 0:
        return [finding("REG3", "evidence/",
                        "thresholds.advanced_plateau_rounds 必须为正整数，当前 %r" % (raw,))]
    its = state.get("iterations") or []
    open_its = [it for it in its if it.get("status") == "open"]
    if open_its:
        findings.append(finding("REG3", "evidence/",
                                "存在开放迭代 %s：V13 收口前必须全部闭合"
                                "（enhanced/directed 也不得开放）"
                                % "、".join(str(it.get("id")) for it in open_its)))
    closed_advanced = [it for it in its
                       if it.get("tier") == "advanced" and it.get("status") == "closed"]
    last_n = closed_advanced[-rounds:]
    if len(last_n) < rounds:
        findings.append(finding("REG3", "evidence/",
                                "进阶瓶颈未满足：已严格闭合的进阶迭代 %d 轮，"
                                "未达配置的 %d 轮"
                                % (len(closed_advanced), rounds)))
    else:
        stale = [str(it.get("id")) for it in last_n
                 if it.get("hits") or not it.get("closed_evidence")]
        if stale:
            findings.append(finding("REG3", "evidence/",
                                    "进阶瓶颈未满足：最近 %d 轮存在新增有效命中或缺闭合证据：%s"
                                    % (rounds, "、".join(stale))))
    return findings
    # 未声明 sim_mode 的停点无仿真判据，返回空。
    return findings
