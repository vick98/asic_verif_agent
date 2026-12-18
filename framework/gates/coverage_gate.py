# 作者：vick
# 邮箱：ykun@yk9811.com

"""覆盖率收集闸门（CC1–CC5 + COV 阈值）：中间收集与最终准出分离。

verification-flow-rework（方案 §9.3）：闸门行为读停点的 coverage_mode 字段，
不按停点号分支——
- collect（中间收集）：只查数据真实且非空、绑定本轮回归（based_on_sim）、
  摘要一致与逐 bin 归因；**不查阈值**——中间迭代允许覆盖率低于最终阈值；
- final（最终准出）：在 collect 判据之上加阈值（剖面 coverage_defaults 基准，
  cov_gate.txt 只能上调、下调要有 COV 豁免）、功能覆盖闭合与 final 绑定
  （scope.final，只认标记为最终收集的运行）。
"""

import os

import yaml

from framework.coverage import audit
from framework.engine.runs import (
    case_set_digest, is_full_stage, latest_full_regression, run_inputs_digest,
)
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


def _final_regression(state):
    """最终全量回归：scenario=sys、不带 --tc、全量口径且带 --final 标志。"""
    for run in reversed(state.get("runs") or []):
        if run.get("capability") != "sim":
            continue
        scope = run.get("scope") or {}
        if scope.get("scenario") != "sys" or scope.get("tc"):
            continue
        if not is_full_stage(run):
            continue
        if not scope.get("final"):
            continue
        return run
    return None


def _cov_map(base):
    path = os.path.join(base, "cov_doc", "cov_map.yaml")
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            return yaml.safe_load(fh) or {}
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return {}


def _registered_bins(data):
    """cov_map 里登记的全部 bin（跨 feature/parameter/cross 三类，带所属类别）。"""
    out = []
    if not isinstance(data, dict):
        return out
    for kind in ("features", "parameters", "crosses", "groups"):
        for item in data.get(kind) or []:
            if not isinstance(item, dict):
                continue
            for key in ("bins", "bin", "coverpoints"):
                value = item.get(key)
                if isinstance(value, str):
                    value = [value]
                if isinstance(value, list):
                    for bin_name in value:
                        out.append((str(bin_name), str(item.get("cov_id") or item.get("feature") or kind)))
    return out


def scan(root, name, stop, state, base):
    rel = "evidence/%s_cov_report.md" % name
    text = read_rel(base, rel)
    findings = []
    if not text:
        return [finding("CC0", rel, "缺少覆盖率报告 %s" % rel)]
    mode = str(stop.get("coverage_mode") or "collect")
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
    if "未覆盖归因" not in text:
        findings.append(finding("CC1", rel, "缺未覆盖归因章"))
    if mode != "final":
        # 中间收集到此为止：真实、绑定、摘要一致、归因。阈值留给最终准出。
        return findings
    # ---- 最终准出（coverage_mode: final）----
    if not (run.get("scope") or {}).get("final"):
        findings.append(finding("CC5", rel,
                                "最终准出只认 final 收集（run --final --coverage 重跑后入档）"))
    # V14 收口前不得有任何开放迭代（方案 §9.1：受控迭代先闭合留证据）。
    open_its = [str(item.get("id") or "") for item in state.get("iterations") or []
                if item.get("status") == "open"]
    if open_its:
        findings.append(finding("CC4", rel,
                                "存在开放迭代 %s：先闭合（iteration close）再收口 V14"
                                % "、".join(open_its)))
    # 最终全量回归：必须是带 final 的全量 pass，且本覆盖率绑定它（方案 §11.3：
    # 最终 coverage 绑定最终全量回归，不能只拿"最新一次 sim"充数）。
    sim = _final_regression(state)
    if not sim or sim.get("status") != "pass":
        findings.append(finding("CC4", rel,
                                "缺最终全量回归 pass 记录（run sim --scenario sys --final）"))
    elif not (sim.get("checks") or {}).get("full_regression"):
        findings.append(finding("CC4", rel, "最终全量回归未声明 full_regression"))
    else:
        bound = (run.get("scope") or {}).get("based_on_sim") or ""
        if not bound:
            findings.append(finding("CC4", rel, "覆盖率记录未绑定全量回归（based_on_sim 为空）"))
        elif bound != (sim.get("id") or ""):
            findings.append(finding("CC4", rel,
                                    "覆盖率依据 %s，最终全量回归 %s，需重跑"
                                    % (bound, sim.get("id"))))
    # active 用例集摘要：coverage 记录必须登记且与当前一致（缺登记即绕过）。
    cov_case_set = (run.get("scope") or {}).get("case_set")
    if not cov_case_set:
        findings.append(finding("CC4", rel,
                                "覆盖率记录未登记 active 用例集摘要（scope.case_set）"))
    elif cov_case_set != case_set_digest(root, name):
        findings.append(finding("CC4", rel,
                                "覆盖率的 active 用例集与当前不一致，需重跑最终收集"))
    # 逐 bin 准出（方案 §11.3）：登记的每个 bin 必须命中或有效豁免，
    # 不能拿聚合 func=100 绕过逐 bin 证据。
    data = _cov_map(base)
    bins = _registered_bins(data or {})
    bin_hits = (run.get("checks") or {}).get("bin_hits") or {}
    if bins and not isinstance(bin_hits, dict):
        findings.append(finding("CC6", rel,
                                "覆盖率记录缺逐 bin 明细（checks.bin_hits），"
                                "不能用聚合 func 绕过最终准出"))
        bin_hits = {}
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
    # 逐 bin：登记 bin 未命中即违例（where=bin 名，可按 bin 定向豁免）。
    waived_bins = {w.get("where") for w in state.get("waivers") or []
                   if w.get("rule") == "CC6" and w.get("decision") in live}
    for bin_name, cov_id in bins:
        try:
            hit = float(bin_hits.get(bin_name) or 0)
        except (TypeError, ValueError):
            hit = 0.0
        if hit > 0:
            continue
        if bin_name in waived_bins:
            continue
        findings.append(finding("CC6", bin_name,
                                "登记 bin %s（%s）未命中且无豁免；归因、补例或按 bin 登记豁免"
                                % (bin_name, cov_id)))
    return findings
