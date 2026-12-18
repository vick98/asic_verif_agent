# 作者：vick
# 邮箱：ykun@yk9811.com

"""迭代（iteration）状态与流转：受控增量的台账与闭合证据。

verification-flow-rework（方案 §9.1/§9.2/§11.2）：每轮进阶/增强/定向补例在
state["iterations"] 里留一个条目（IT-ID），记录触发来源、用例集、回归与覆盖率
R 号、覆盖洞归因与闭合证据；V13/V14 停点保持进行中直到各自阶段退出条件满足，
每轮追加证据、不复制停点。签核（V16）拒绝开放迭代。

条目形状：{id, tier, trigger, cases, regression, coverage, hits, gaps, status,
closed_evidence, note, time}。
"""

from framework.engine.runs import EngineError
from framework.engine.runtime import current_time as now
from framework.state import record_event, state_txn

TIERS = ("advanced", "enhanced", "directed")


def open_iterations(state):
    """仍开放的迭代条目（副本列表）。"""
    return [dict(item) for item in state.get("iterations") or []
            if item.get("status") == "open"]


def _find(state, it_id):
    for item in state.get("iterations") or []:
        if item.get("id") == it_id:
            return item
    raise EngineError("没有迭代 %s（iteration list 查看）" % it_id)


def iteration_open(root, name, tier, trigger, cases, note=""):
    """开一轮迭代；返回 IT 号。tier 必须是 advanced/enhanced/directed。"""
    tier = str(tier or "").strip().lower()
    if tier not in TIERS:
        raise EngineError("迭代层级须为 %s，收到 %r" % ("/".join(TIERS), tier))
    case_list = [str(item).strip() for item in (cases or []) if str(item).strip()]
    if not case_list:
        raise EngineError("迭代要写明至少一个新增/修改的 CASE-ID（--cases）")
    with state_txn(root, name, cmd="iteration_open") as state:
        seq = state.setdefault("seq", {})
        seq["IT"] = int(seq.get("IT", 0)) + 1
        it_id = "IT-%03d" % seq["IT"]
        entry = {
            "id": it_id, "tier": tier, "trigger": str(trigger or "").strip(),
            "cases": case_list, "regression": "", "coverage": "",
            "hits": [], "gaps": [], "status": "open", "closed_evidence": "",
            "note": str(note or "").strip(), "time": now(),
        }
        state.setdefault("iterations", []).append(entry)
        record_event(state, "迭代开启", obj=it_id,
                     evidence="层级 %s；触发 %s；用例 %s"
                     % (tier, entry["trigger"] or "（未写）", "、".join(case_list)))
    return it_id


def iteration_record(root, name, it_id, regression="", coverage="",
                     hits=None, gaps=None):
    """登记一轮迭代的回归/覆盖率 R 号与覆盖洞归因（可多次追加）。"""
    regression = str(regression or "").strip()
    coverage = str(coverage or "").strip()
    hit_list = [str(item).strip() for item in (hits or []) if str(item).strip()]
    gap_list = [str(item).strip() for item in (gaps or []) if str(item).strip()]
    if not regression and not coverage and not hit_list and not gap_list:
        raise EngineError("iteration record 至少要写 --regression/--coverage/--hits/--gaps 之一")
    with state_txn(root, name, cmd="iteration_record") as state:
        item = _find(state, it_id)
        if item.get("status") != "open":
            raise EngineError("迭代 %s 已闭合，审计证据不可再修改" % it_id)
        if regression:
            item["regression"] = regression
        if coverage:
            item["coverage"] = coverage
        if hit_list:
            item["hits"] = sorted(set((item.get("hits") or []) + hit_list))
        if gap_list:
            item["gaps"] = sorted(set((item.get("gaps") or []) + gap_list))
        record_event(state, "迭代登记", obj=it_id,
                     evidence="回归 %s；覆盖率 %s；新增命中 %s；覆盖洞 %s"
                     % (regression or item.get("regression") or "—",
                        coverage or item.get("coverage") or "—",
                        "、".join(hit_list) or "—", "、".join(gap_list) or "—"))
    return it_id


def iteration_close(root, name, it_id, evidence):
    """闭合一轮迭代：必须已绑定回归 R 号并给出闭合证据（归因/裁决/用例集摘要）。"""
    text = str(evidence or "").strip()
    if not text:
        raise EngineError("迭代闭合要写明证据（--evidence：归因结论或裁决号/运行记录号）")
    with state_txn(root, name, cmd="iteration_close") as state:
        item = _find(state, it_id)
        if item.get("status") == "closed":
            raise EngineError("迭代 %s 已闭合" % it_id)
        if not item.get("regression"):
            raise EngineError("迭代 %s 还没有回归记录（iteration record --regression R 号）"
                              % it_id)
        if not item.get("coverage"):
            raise EngineError("迭代 %s 还没有覆盖率记录（iteration record --coverage R 号；"
                              "每轮闭环必须有累计合并覆盖率证据，方案 §9.2）" % it_id)
        # 闭合验真证据（方案 §9.1/硬不变量 1）：伪 R 号、失败/轻档回归、未绑定
        # 本迭代的运行、active 集漂移的记录都不能闭合。
        _validate_regression(root, name, state, it_id, str(item["regression"]))
        _validate_coverage(root, name, state, it_id, str(item["coverage"]),
                           str(item["regression"]))
        item["status"] = "closed"
        item["closed_evidence"] = text
        record_event(state, "迭代闭合", obj=it_id,
                     evidence="%s；回归 %s；覆盖率 %s"
                     % (text, item.get("regression") or "—",
                        item.get("coverage") or "—"))
    return it_id


def _find_run(state, rid):
    for run in state.get("runs") or []:
        if run.get("id") == rid:
            return run
    return None


def _validate_regression(root, name, state, it_id, rid):
    """闭合用的回归 R 号必须是真实、pass、全量口径、绑定本迭代与当前用例集。"""
    from framework.engine.runs import case_set_digest, is_full_stage
    run = _find_run(state, rid)
    where = "迭代 %s 的回归 %s" % (it_id, rid)
    if run is None:
        raise EngineError("%s：运行记录不存在（R 号必须是真实运行，不接受自报）" % where)
    if run.get("capability") != "sim" or run.get("status") != "pass":
        raise EngineError("%s：不是 pass 的 sim 运行（%s/%s）"
                          % (where, run.get("capability"), run.get("status")))
    scope = run.get("scope") or {}
    if not is_full_stage(run):
        raise EngineError("%s：轻运行档不作迭代回归证据（scope.stage=%s）"
                          % (where, scope.get("stage") or "full"))
    if not (run.get("checks") or {}).get("full_regression"):
        raise EngineError("%s：未达全量口径（checks.full_regression 缺失）" % where)
    if str(scope.get("iteration") or "") != it_id:
        raise EngineError("%s：未绑定本迭代（scope.iteration=%r，应为 %s；"
                          "用 run sim --scenario sys --iteration %s 重跑）"
                          % (where, scope.get("iteration"), it_id, it_id))
    if scope.get("case_set") != case_set_digest(root, name):
        raise EngineError("%s：active 用例集与当前不一致（case_set 漂移），需重跑" % where)


def _validate_coverage(root, name, state, it_id, rid, regression_rid):
    """闭合用的覆盖率 R 号必须真实、pass，且 based_on_sim 绑定本轮回归。"""
    from framework.engine.runs import case_set_digest
    run = _find_run(state, rid)
    where = "迭代 %s 的覆盖率 %s" % (it_id, rid)
    if run is None:
        raise EngineError("%s：运行记录不存在（R 号必须是真实运行）" % where)
    if run.get("capability") != "coverage" or run.get("status") != "pass":
        raise EngineError("%s：不是 pass 的 coverage 运行（%s/%s）"
                          % (where, run.get("capability"), run.get("status")))
    scope = run.get("scope") or {}
    if str(scope.get("based_on_sim") or "") != regression_rid:
        raise EngineError("%s：未绑定本轮回归 %s（based_on_sim=%r；覆盖率必须绑定"
                          "本轮全量回归）" % (where, regression_rid,
                                             scope.get("based_on_sim")))
    if scope.get("case_set") != case_set_digest(root, name):
        raise EngineError("%s：active 用例集与当前不一致（case_set 漂移），需重跑" % where)


def next_steps(state):
    """tick 清单用：开放迭代的下一步提示（每条一个迭代）。"""
    out = []
    for item in open_iterations(state):
        out.append("迭代 %s（%s）：%s" % (item["id"], item.get("tier", ""), _step_text(item)))
    return out


def _step_text(item):
    """迭代闭环（方案 §9.2）里的下一步：回归 → 累计覆盖率 → 归因补例 → 闭合。"""
    if not item.get("regression"):
        return "跑当前 active 用例集回归并登记 R 号（run sim --scenario sys --iteration %s）" % item["id"]
    if not item.get("coverage"):
        return "收集累计合并覆盖率并登记 R 号（run coverage --iteration %s）" % item["id"]
    if item.get("gaps"):
        return "归因覆盖洞并补例/补约束/登记豁免：%s" % "、".join(item["gaps"])
    return "闭合本轮迭代（iteration close --id %s --evidence …）" % item["id"]
