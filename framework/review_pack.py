# 作者：vick
# 邮箱：ykun@yk9811.com

"""停点审核材料与里程碑审阅包（范围内、当前版、可增量阅读）。"""

import os

from framework.flow import milestones as flow_milestones, product_path
from framework.state import state_read, stop_row, sys_dir
from framework.engine.runs import latest_full_regression, latest_run


def _findings(root, name, sid, state):
    from framework.gates.run import run_gates
    return run_gates(root, name, sid, state)


def _review_entries(state, sids):
    """每个停点只取最后一次登记；完整历史仍保留在 state/events 中。"""
    wanted = {int(sid) for sid in sids}
    entries = []
    for row in state.get("stops") or []:
        sid = int(row.get("id") or 0)
        if sid not in wanted:
            continue
        reviews = row.get("reviews") or []
        if reviews:
            entries.append((sid, reviews[-1]))
    return entries


def _record_lines(state, sids):
    lines = []
    for sid, rev in _review_entries(state, sids):
        lines.append("- 停点 %s %s：%s 审查者 %s；报告 %s（发现 %s；指纹 %s）"
                     % (sid, rev.get("kind", ""), rev.get("author", ""),
                        rev.get("reviewer", ""), rev.get("report", ""),
                        rev.get("findings", ""), rev.get("digest", "")))
    return lines


def _problems(state, sids=None):
    wanted = {int(sid) for sid in sids} if sids is not None else None
    lines = []
    for problem in state.get("problems") or []:
        if not problem.get("open", True):
            continue
        related = wanted is None or int(problem.get("stop") or 0) in wanted
        related = related or bool(wanted & {int(x) for x in problem.get("blocks") or [] if str(x).isdigit()})
        if related:
            lines.append("- %s（%s，停点 %s）：%s"
                         % (problem.get("id"), problem.get("kind", ""),
                            problem.get("stop", ""), problem.get("text", "")))
    return lines


def _items(state):
    return ["- %s（%s/%s）：%s" % (item.get("id"), item.get("kind", ""), item.get("side", ""),
                                  item.get("text", ""))
            for item in state.get("items") or []]


def _decision_lines(root, name, state, sids):
    from framework.engine.decisions import record_kind_hints
    wanted = {int(sid) for sid in sids}
    lines = []
    for rows in (state.get("decisions") or {}).values():
        for row in rows:
            if int(row.get("stop") or 0) not in wanted or row.get("withdrawn"):
                continue
            text = "- `%s`（%s，停点 %s）：%s" % (
                row.get("id"), row.get("kind", ""), row.get("stop"), row.get("content", ""))
            if row.get("kind") == "记录":
                hints = record_kind_hints(root, name, row.get("content", ""))
                if hints:
                    text += "；**疑似方向/数值：%s**" % "、".join(hints)
            lines.append(text)
    return lines


def _waiver_lines(state):
    live = {row.get("id") for rows in (state.get("decisions") or {}).values()
            for row in rows if not row.get("withdrawn")}
    return ["- %s %s ← `%s`" % (item.get("rule"), item.get("where"), item.get("decision"))
            for item in state.get("waivers") or [] if item.get("decision") in live]


def _evidence_lines(state, sids):
    """只列本里程碑实际依赖的证据，不平铺全局最近运行。"""
    wanted = {int(sid) for sid in sids}
    selected = []

    def add(label, run):
        if run and run.get("id") not in {item.get("id") for _, item in selected}:
            selected.append((label, run))

    if 11 in wanted:
        add("平台自测", latest_run(state, "sim", "selftest"))
    if 12 in wanted:
        add("冒烟", latest_run(state, "sim", "smoke"))
    if wanted & {13, 16}:
        add("全量回归", latest_full_regression(state))
    if wanted & {14, 16}:
        add("覆盖率", latest_run(state, "coverage"))
    if wanted & {15, 16}:
        add("GLS", latest_run(state, "sim", "gls"))
    return ["- %s：%s %s（%s）" % (label, run.get("id"), run.get("capability"), run.get("status"))
            for label, run in selected]


def _review_finding_excerpts(root, name, state, sids):
    """当前审查的五列表摘录；每份最多五条数据行，原文保留链接。"""
    base = sys_dir(root, name)
    lines = []
    for sid, rev in _review_entries(state, sids):
        rel = str(rev.get("report") or "")
        lines += ["### 停点 %d 审查发现" % sid, "", "报告：`%s`" % rel, ""]
        path = os.path.join(base, rel)
        if not os.path.isfile(path):
            lines.append("- 报告缺失")
            continue
        with open(path, encoding="utf-8", errors="replace") as fh:
            raw = fh.read().splitlines()
        start = next((i for i, line in enumerate(raw)
                      if line.strip().startswith("| 发现编号 |")), None)
        if start is None:
            lines.append("- 报告明确无发现或未提供五列表")
            continue
        table = []
        for line in raw[start:]:
            if not line.strip().startswith("|"):
                break
            table.append(line)
        if len(table) > 7:
            lines += table[:7] + ["", "- 其余发现见原报告"]
        else:
            lines += table
        lines.append("")
    return lines


def review_text(root, name, stop_id):
    """单个停点审核材料：只含本停点审查和全局在办阻断。"""
    state = state_read(root, name)
    model = __import__("framework.flow", fromlist=["load"]).load()
    stop = model["by_id"].get(int(stop_id))
    if stop is None:
        return "没有停点 %s" % stop_id
    row = stop_row(state, stop_id)
    lines = ["# 停点 %d %s 审核材料" % (stop_id, stop["name"]), "",
             "> **生成物，请勿手改**：由 `review <sys> --stop %d` 按需渲染。" % stop_id, "",
             "- 状态：%s；产物：%s" % (row["state"], product_path(stop, name)), ""]
    findings = _findings(root, name, stop_id, state)
    lines += ["## 闸门发现", ""]
    if not findings:
        lines.append("- 无")
    for item in findings:
        lines.append("- [%s] %s：%s" % (item.get("rule"), item.get("where"), item.get("detail")))
    lines += ["", "## 当前审查记录", ""] + (_record_lines(state, [stop_id]) or ["- 无"])
    lines += ["", "## 相关未关闭问题", ""] + (_problems(state, [stop_id]) or ["- 无"])
    lines += ["", "## 在途事项", ""] + (_items(state) or ["- 无"])
    lines += ["", "## 审查发现摘录", ""] + _review_finding_excerpts(root, name, state, [stop_id])
    return "\n".join(lines) + "\n"


def _stop_section(root, name, state, sid):
    model = __import__("framework.flow", fromlist=["load"]).load()
    stop = model["by_id"][sid]
    row = stop_row(state, sid)
    lines = ["### 停点 %d %s（%s）" % (sid, stop["name"], row["state"]),
             "- 产物：`%s`；指纹：`%s`" % (product_path(stop, name), row.get("fingerprint") or "—")]
    findings = _findings(root, name, sid, state)
    if findings:
        lines.append("- 闸门未过：")
        for item in findings[:6]:
            lines.append("  - [%s] %s：%s" % (item.get("rule"), item.get("where"), item.get("detail")))
    else:
        lines.append("- 闸门：通过（无阻断发现）")
    return lines


def milestone_report(root, name, mid):
    """里程碑审阅包：覆盖范围内的当前证据、相关裁决与确定性摘录。"""
    state = state_read(root, name)
    m = next((item for item in flow_milestones() if item["id"] == mid), None)
    if m is None:
        return "没有里程碑 %s" % mid
    covered = [int(x) for x in m.get("covers") or []]
    lines = ["# 里程碑 %s %s 审阅包" % (mid, m.get("name", "")), "",
             "> **生成物，请勿手改**：由 `milestone %s show --id %s` 按需重生成。" % (name, mid), "",
             "- 覆盖停点：%s" % "、".join(str(x) for x in covered),
             "- 阻塞：%s" % ("、".join(str(x) for x in (m.get("blocks") or [])) or "无"),
             "- 终态确认：%s" % ("终端照抄" if m.get("terminal") else "点选确认"), ""]
    notes = os.path.join(sys_dir(root, name), "milestone_notes", "%s.md" % mid)
    lines += ["## 结论摘要", ""]
    if os.path.isfile(notes):
        with open(notes, encoding="utf-8") as fh:
            lines += [line.rstrip() for line in fh if line.strip()]
    else:
        lines.append("- （未写 milestone_notes/%s.md）" % mid)
    lines += ["", "## 覆盖停点", ""]
    for sid in covered:
        lines.extend(_stop_section(root, name, state, sid))
        lines.append("")
    lines += ["## 当前审查记录", ""] + (_record_lines(state, covered) or ["- 无（本范围以运行证据审查）"])
    lines += ["", "## 相关裁决", ""] + (_decision_lines(root, name, state, covered) or ["- 无"])
    lines += ["", "## 有效豁免", ""] + (_waiver_lines(state) or ["- 无"])
    lines += ["", "## 未关闭问题", ""] + (_problems(state, covered) or ["- 无"])
    lines += ["", "## 在途事项", ""] + (_items(state) or ["- 无"])
    lines += ["", "## 绑定运行证据", ""] + (_evidence_lines(state, covered) or ["- 无"])
    if set(covered) & {13, 16}:
        cases_dir = os.path.join(sys_dir(root, name), "cases")
        cases = sorted(fn for fn in os.listdir(cases_dir) if fn.endswith(".json"))[:3] \
            if os.path.isdir(cases_dir) else []
        lines += ["", "## 确定性抽样", ""]
        lines += ["- `cases/%s`" % fn for fn in cases] or ["- 无 case record"]
    entries = _review_entries(state, covered)
    if entries:
        lines += ["", "## 当前审查发现摘录", ""] + _review_finding_excerpts(root, name, state, covered)
    lines += ["", "## 确认命令", "",
              "python3 script/framework.py milestone %s show --id %s" % (name, mid),
              "python3 script/framework.py milestone %s confirm --id %s %s"
              % (name, mid, ('--confirm "确认 %s 验证签核放行（MV3）通过"' % name)
                 if m.get("terminal") else "--pick 通过")]
    return "\n".join(lines) + "\n"
