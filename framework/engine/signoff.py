# 作者：vick
# 邮箱：ykun@yk9811.com

"""验证签核记录渲染与送审闸门。"""

import hashlib
import os

from framework.flow import load as load
from framework.state import stop_row, sys_dir
from framework.engine.runtime import EngineError, SIGNOFF_FOLDER, _dut_name
from framework.engine.runs import inputs_digest, latest_full_regression


def _latest_run(state, cap):
    for run in reversed(state.get("runs") or []):
        if run.get("capability") == cap:
            return run
    return None


def _folder_digest(base, folder):
    path = os.path.join(base, folder)
    if not os.path.isdir(path):
        return ""
    digest = hashlib.sha256()
    for dirpath, dirnames, files in os.walk(path):
        dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
        for fn in sorted(files):
            full = os.path.join(dirpath, fn)
            digest.update(os.path.relpath(full, base).replace(os.sep, "/").encode())
            with open(full, "rb") as fh:
                digest.update(fh.read())
    return digest.hexdigest()[:12]


def _signoff_stop_id():
    for stop in load()["stops"]:
        if "signoff" in (stop.get("gates") or []):
            return int(stop["id"])
    return 0


def _require_gates(root, name, state, stop, allow_violation):
    from framework.gates.run import run_gates
    findings = run_gates(root, name, stop["id"], state, allow_violation=allow_violation)
    blocking = [item for item in findings if item.get("level") != "hint"]
    if blocking:
        item = blocking[0]
        raise EngineError("闸门未过：[%s] %s" % (item.get("rule", "?"), item.get("detail") or item),
                          findings)
    if "signoff" in (stop.get("gates") or []):
        render_signoff(root, name, state)


def _package_id(base):
    rel = os.path.join(base, "input", os.path.basename(base) + "_handoff.yaml")
    if not os.path.isfile(rel):
        return "（无交付包）"
    try:
        import yaml
        with open(rel, encoding="utf-8") as fh:
            spec = yaml.safe_load(fh) or {}
        return str(spec.get("package") or "（无）")
    except (OSError, ValueError):
        return "（读不出）"


def render_signoff(root, name, state, confirm=""):
    """渲染验证签核记录：只引用记录号与摘要，不抄日志。"""
    base = sys_dir(root, name)
    stop = load()["by_id"].get(_signoff_stop_id()) or {}
    quote = confirm or (stop_row(state, stop.get("id", 0)).get("confirm_quote") or "")
    sim = latest_full_regression(state)
    cov = _latest_run(state, "coverage")
    gls = None
    for run in reversed(state.get("runs") or []):
        if run.get("capability") == "sim" and (run.get("scope") or {}).get("scenario") == "gls":
            gls = run
            break
    checks = (sim or {}).get("checks") or {}
    cov_checks = (cov or {}).get("checks") or {}
    lines = [
        "# %s 验证签核" % name, "",
        "> **生成物，请勿手改**：由引擎按 state.json、运行记录与交付包渲染；只引用记录号与摘要。",
        "> 重生成：`python3 script/framework.py gate %s --stop 16`" % name, "",
        "## 2. 范围与版本", "",
        "- 验证实例：%s；交付包：%s" % (name, _package_id(base)),
        "- RTL/网表摘要：%s；TB 摘要：%s；模型/参考摘要：%s；golden 摘要：%s"
        % (_folder_digest(base, "input/handoff") or "（无）",
           _folder_digest(base, "testbench") or "（无）",
           _folder_digest(base, "model") or "（无）",
           _folder_digest(base, "testbench/%s/data" % _dut_name(root, name)) or "（无）"),
        "- 工具：%s" % ("；".join("%s %s" % item for item in sorted(
            ((sim or {}).get("checks") or {}).get("tool_versions", {}).items())) or "（未记录）"),
        "", "## 3. 计划闭合", "",
        "- 追溯矩阵：vplan_doc/%s_trace_matrix.md；功能点闭合见矩阵与覆盖率报告。" % name,
        "", "## 4. 覆盖率", "",
        "- 覆盖率运行：%s %s（line %s / cond %s / fsm %s / tgl %s / func %s）"
        % ((cov or {}).get("id", "（无）"), (cov or {}).get("status", ""),
           cov_checks.get("line", "—"), cov_checks.get("cond", "—"),
           cov_checks.get("fsm", "—"), cov_checks.get("tgl", "—"), cov_checks.get("func", "—")),
        "", "## 5. 回归", "",
        "- 全量回归：%s %s（用例 %s，PASS %s / FAIL %s，全量=%s）"
        % ((sim or {}).get("id", "（无）"), (sim or {}).get("status", ""),
           checks.get("observed_cases", "—"), checks.get("result_pass", "—"),
           checks.get("result_fail", "—"), checks.get("full_regression", "—")),
        "", "## 6. 断言", "",
        "- 断言失败：%s（运行记录 checks.assert_fail；0 为通过）" % checks.get("assert_fail", "—"),
        "", "## 7. 缺陷与豁免", "",
        "- 在途调试事项：%d；未关闭阻断：%d" % (len(state.get("items") or []),
                                                len([p for p in state.get("problems") or []
                                                     if p.get("kind") == "阻断" and p.get("open", True)])),
        "- 豁免：%s" % ("；".join("%s %s ← %s" % (w.get("rule", ""), w.get("where", ""), w.get("decision", ""))
                                  for w in state.get("waivers") or []) or "（无）"),
        "", "## 8. GLS", "",
        "- 网表仿真：%s %s" % ((gls or {}).get("id", "（无）"), (gls or {}).get("status", "")),
        "", "## 9. 工具与可复现", "",
        "- 输入摘要：%s" % inputs_digest(root, name, capability="sim")[:16],
        "- 签核记录可按运行记录与交付包 id 复现。",
        "", "## 10. 残余风险", "",
        "- 未覆盖/未解释项：见覆盖率报告与签核审查记录；无则写“无”。",
        "", "## 11. 结论", "",
        "- 放行：%s" % (quote or "（未记录：以 MV3 确认记录为准）"),
        "",
    ]
    path = os.path.join(base, SIGNOFF_FOLDER, "%s_verif_signoff.md" % name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
