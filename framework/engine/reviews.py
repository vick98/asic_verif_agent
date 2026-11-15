# 作者：vick
# 邮箱：ykun@yk9811.com

"""独立审查记录与审查报告解析计数（验证框架：停点级/签核级，无逐模块审查）。"""

import hashlib
import json
import os
import re

from framework.flow import (
    load as load,
    product_path as product_path,
    stop_review as flow_stop_review,
)
from framework.engine.runtime import (
    EngineError,
    _check_stop_id,
    _product_digest,
    _require_action,
    current_handoff_rel,
    resolve_rel,
    current_time as now,
)
from framework.engine.runs import inputs_digest
from framework.state import record_event, state_txn, stop_row, sys_dir

REVIEW_COLUMNS = ("发现编号", "级别", "位置", "建议", "处置")
_ACCEPT_RISK_RE = re.compile(r"^接受风险\s*[（(]\s*([A-Za-z]+\d*-\d+)\s*[）)]")


def _newest_mtime(path):
    if os.path.isfile(path):
        return os.path.getmtime(path)
    if not os.path.isdir(path):
        return 0.0
    newest = 0.0
    for dirpath, dirnames, files in os.walk(path):
        dirnames[:] = [item for item in dirnames if item != "__pycache__"]
        for fn in files:
            newest = max(newest, os.path.getmtime(os.path.join(dirpath, fn)))
    return newest


def _review_product(base, sid, module=""):
    stop = load()["by_id"][sid]
    name = os.path.basename(base)
    return os.path.join(base, resolve_rel(os.path.dirname(base), name,
                                          product_path(stop, name)))


def _review_inputs(root, name, sid):
    """审查报告必须晚于指纹覆盖的全部产品、输入和当前交付包。"""
    stop = load()["by_id"][sid]
    base = sys_dir(root, name)
    paths = [_review_product(base, sid)]
    for raw in stop.get("inputs") or []:
        rel = resolve_rel(root, name, raw)
        if rel.rstrip("/") == "input/handoff":
            rel = current_handoff_rel(root, name)
        if rel:
            paths.append(os.path.join(base, rel))
    current = current_handoff_rel(root, name)
    if current:
        paths.append(os.path.join(base, current))
    paths.append(os.path.join(base, "input", "%s_handoff.yaml" % name))
    return paths


def _table_cells(line):
    text = line.strip()
    if not (text.startswith("|") and text.endswith("|")):
        return None
    return [cell.strip() for cell in text.strip("|").split("|")]


def _parse_review_report(text):
    lines = text.splitlines()
    header_at = None
    for index, line in enumerate(lines):
        if _table_cells(line) == list(REVIEW_COLUMNS):
            header_at = index
            break
    if header_at is None:
        if not any("无发现" in line for line in lines):
            raise EngineError(
                "审查报告没有发现表（应为五列：%s），也没有写明“无发现”；"
                "无发现也要明确写出来" % " / ".join(REVIEW_COLUMNS))
        return {"findings": 0, "blocking": 0, "accept_risks": [], "unresolved": []}
    findings = 0
    blocking = 0
    accept_risks = []
    unresolved = []
    for line in lines[header_at + 1:]:
        cells = _table_cells(line)
        if cells is None:
            if line.strip():
                break
            continue
        if all(set(cell) <= set("-: ") for cell in cells):
            continue
        if len(cells) != len(REVIEW_COLUMNS):
            raise EngineError("审查报告发现表的数据行不是 %d 列：%s"
                              % (len(REVIEW_COLUMNS), line.strip()[:80]))
        findings += 1
        level = cells[1]
        action = cells[4]
        risk = _ACCEPT_RISK_RE.match(action)
        if risk:
            accept_risks.append(risk.group(1))
            continue
        if action.startswith("接受风险"):
            raise EngineError(
                "审查报告“处置”写接受风险时必须引用裁决号（形如 接受风险（D1-001））：%s"
                % action[:40])
        if level == "阻断" and not action.startswith("已改"):
            blocking += 1
            unresolved.append("%s（%s）" % (cells[0], action[:40]))
    return {"findings": findings, "blocking": blocking,
            "accept_risks": accept_risks, "unresolved": unresolved}


def _review_report(base, report, products):
    rel = str(report or "").strip()
    if not rel:
        raise EngineError("审查记录必须带 --report report/<文件>.md")
    if not rel.startswith("report/"):
        raise EngineError("审查报告要放在 report/ 下（--report report/<文件>.md），收到 %s" % rel)
    path = os.path.join(base, rel)
    if not os.path.isfile(path):
        raise EngineError("审查报告不存在：%s" % rel)
    if isinstance(products, str):
        products = [products]
    for product in products or []:
        if product and os.path.exists(product) and os.path.getmtime(path) < _newest_mtime(product):
            raise EngineError("审查报告 %s 早于被审输入 %s 的最后一次修改：报告必须是这一版全部输入审出来的"
                              % (rel, os.path.relpath(product, base)))
    with open(path, "rb") as fh:
        raw = fh.read()
    text = raw.decode("utf-8", errors="replace")
    parsed = _parse_review_report(text)
    return rel, hashlib.sha256(raw).hexdigest()[:12], parsed


def _review_digest(root, name, sid, kind):
    if kind == "signoff_review":
        return inputs_digest(root, name)
    stop = load()["by_id"][sid]
    return _product_digest(root, name, stop)


def review_record(root, name, stop, module="", author="", reviewer="", findings=None,
                  blocking=None, report=""):
    """登记停点级/签核级独立审查记录；作者≠审查者、阻断发现为 0、报告晚于产物。"""
    sid = _check_stop_id(stop, "审查记录的停点号")
    kind = flow_stop_review(sid)
    if kind == "none":
        raise EngineError("行 %d 的 review 要求是 none：以闸门与运行记录为审查依据，不需要 review record" % sid)
    author = str(author or "").strip()
    reviewer = str(reviewer or "").strip()
    base = sys_dir(root, name)
    report_rel, report_digest, parsed = _review_report(base, report, _review_inputs(root, name, sid))
    _require_action("review_record", {
        "author": author, "reviewer": reviewer,
        "findings_count": parsed["findings"], "blocking": parsed["blocking"],
    })
    if findings is not None and int(findings) != parsed["findings"]:
        raise EngineError("--findings %d 与报告解析出的 %d 条不一致" % (int(findings), parsed["findings"]))
    if blocking is not None and int(blocking) != parsed["blocking"]:
        raise EngineError("--blocking %d 与报告解析出的 %d 条不一致" % (int(blocking), parsed["blocking"]))
    digest = _review_digest(root, name, sid, kind)
    with state_txn(root, name, cmd="review_record") as state:
        for did in parsed["accept_risks"]:
            _require_action("problem_close_tradeoff", {"state": state, "decision": did})
        row = stop_row(state, sid)
        duplicate = any(rev.get("kind") == kind and rev.get("digest") == digest
                        and rev.get("report_digest") == report_digest
                        for rev in row.get("reviews") or [])
        if duplicate:
            raise EngineError("停点 %d 的同一产物指纹与报告已登记，拒绝重复审查记录" % sid)
        row.setdefault("reviews", []).append({
            "kind": kind, "author": author, "reviewer": reviewer,
            "findings": parsed["findings"], "digest": digest,
            "report": report_rel, "report_digest": report_digest, "time": now(),
        })
        record_event(state, "审查记录", obj="停点 %d" % sid,
                     evidence="%s 作者 %s 审查者 %s 发现 %d；报告 %s"
                              % (kind, author, reviewer, parsed["findings"], report_rel))
    return "停点 %d 审查记录已登记（%s，报告 %s）" % (sid, kind, report_rel)


def archive_review(root, name, stop, report, conclusion=""):
    """用 sidecar 归档审查报告，不改动已绑定指纹的报告正文。"""
    sid = _check_stop_id(stop, "归档审查的停点号")
    rel = str(report or "").strip()
    conclusion = str(conclusion or "").strip() or "发现已处置，后续以裁决与问题清单为准"
    with state_txn(root, name, cmd="review_archive") as state:
        row = stop_row(state, sid)
        if row.get("state") != "完成（审核通过）" or not row.get("fingerprint"):
            raise EngineError("停点 %d 尚未完成，不能归档审查报告" % sid)
        candidates = [rev for rev in row.get("reviews") or [] if rev.get("report") == rel]
        if not candidates:
            raise EngineError("停点 %d 没有引用报告 %s 的审查记录" % (sid, rel))
        rev = candidates[-1]
        if rev.get("digest") != _review_digest(root, name, sid, rev.get("kind")):
            raise EngineError("报告 %s 不是当前指纹对应的审查，不能归档" % rel)
        if rev.get("archive"):
            raise EngineError("报告 %s 已归档，不重复归档" % rel)
        ok, reason, _ = _review_record_ok(root, name, state, sid)
        if not ok:
            raise EngineError("报告归档前审查证据无效：%s" % reason)
        archive_rel = rel + ".archive.json"
        archive = {
            "generated": "review archive（生成物，请勿手改）",
            "regenerate": "python3 script/framework.py review %s archive --stop %d --report %s"
                          % (name, sid, rel),
            "time": now(), "stop": sid, "report": rel,
            "report_digest": rev.get("report_digest"),
            "product_digest": rev.get("digest"), "conclusion": conclusion,
            "tracking": "decision list / problem list（仅仍打开的问题进入在办视图）",
        }
        from framework.state import _atomic_write
        _atomic_write(os.path.join(sys_dir(root, name), archive_rel),
                      json.dumps(archive, ensure_ascii=False, indent=2) + "\n")
        rev["archive"] = archive
        record_event(state, "审查归档", obj="停点 %d" % sid,
                     evidence="%s；完成指纹 %s；%s" % (archive_rel, row["fingerprint"], conclusion))
    return archive_rel


def _review_record_ok(root, name, state, sid):
    """审查记录判据：停点级/签核级，绑当前产物或输入摘要。"""
    sid = int(sid)
    kind = flow_stop_review(sid)
    if kind == "none":
        return True, "", ""
    digest = _review_digest(root, name, sid, kind)
    base = sys_dir(root, name)
    for rev in stop_row(state, sid).get("reviews") or []:
        if rev.get("kind") != kind or rev.get("digest") != digest:
            continue
        path = os.path.join(base, str(rev.get("report") or ""))
        if not os.path.isfile(path):
            return False, "审查报告已缺失：%s" % rev.get("report"), ""
        with open(path, "rb") as fh:
            raw = fh.read()
        if hashlib.sha256(raw).hexdigest()[:12] != rev.get("report_digest"):
            return False, "审查报告登记后已改变：%s" % rev.get("report"), ""
        parsed = _parse_review_report(raw.decode("utf-8", errors="replace"))
        if parsed["blocking"]:
            return False, "审查报告存在未处置阻断：%s" % rev.get("report"), ""
        return True, "", "%s 停点 %d（指纹 %s）" % (kind, sid, digest)
    return False, ("缺对应当前产物指纹的 %s 审查记录："
                   "python3 script/framework.py review %s record --stop %d "
                   "--author <派工号> --reviewer <派工号> --report report/<文件>.md"
                   % (kind, name, sid)), ""


# ---- 占位：验证框架没有逐模块审查，这些符号保留给 state/里程碑渲染兼容 ----

def _module_review_current(state, row, mod, base):
    return False


def _lint_ok(state, module, base):
    return False


def review_current(item, base):
    return False


def module_stale_note(state, base, row, mod):
    return ""


def stale_module_count(state, base):
    return 0


def _module_entry(state, row, mod):
    return None


def _module_override(state, row, mod):
    return ""


def module_state(state, base, row, mod):
    return "未开始"


def _clear_module_override(state, row):
    return None
