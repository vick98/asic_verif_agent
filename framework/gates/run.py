# 作者：vick
# 邮箱：ykun@yk9811.com

"""停点闸门的唯一入口。advance 与 gate 都调用这里。

闸门名 → 检查函数走注册表；`flow_model.yaml` 里出现未注册的闸门名时直接报错
（fail-closed），不允许"写了个名字但没人检查"静默通过。
一次进程内按（停点号, state 摘要, 磁盘输入 mtime）备忘。
"""

import collections
import copy
import hashlib
import json
import os

from framework import flow
from framework.flow import product_path
from framework.state import sys_dir

from framework.gates import (
    coverage_gate, covplan, debugmap, docs, gatelevel, handoff,
    ral, rand, refm, regress, selftest, signoff, sim, smoke, tbstruct, tc, vplan, vspec,
)

_GATE_CACHE = collections.OrderedDict()
_GATE_CACHE_MAX = 256


def _finding(rule, where, detail, level=None):
    item = {"rule": rule, "where": where, "detail": detail}
    if level:
        item["level"] = level
    return item


def _docs(root, name, stop, state, base):
    findings = []
    rel = product_path(stop, name)
    if rel.endswith(".md") and not os.path.isfile(os.path.join(base, rel)):
        findings.append(_finding("docs", rel, "缺少产出 %s" % rel))
    findings.extend(docs.scan_docs(base, stop["id"], state))
    return findings


GATES = {
    "docs": _docs,
    "handoff": handoff.scan,
    "vplan": vplan.scan,
    # 追溯闸门：矩阵存在、表非空、每个功能点的用例列非空（TR2；解析复用 vplan）。
    "trace": vplan.scan_trace,
    "vspec": vspec.scan,
    "tbstruct": tbstruct.scan,
    "rand": rand.scan,
    "refm": refm.scan,
    "golden": refm.scan_golden,
    "ral": ral.scan,
    "covplan": covplan.scan,
    "tc": tc.scan,
    "selftest": selftest.scan,
    "debugmap": debugmap.scan,
    "smoke": smoke.scan,
    "regress": regress.scan,
    "sim": sim.scan,
    "coverage": coverage_gate.scan,
    "gatelevel": gatelevel.scan,
    "signoff": signoff.scan,
}


def known_gates():
    return set(GATES)


def run_gates(root, name, stop_id, state, allow_violation=False):
    key = _gate_cache_key(root, name, stop_id, state, allow_violation)
    if key is not None:
        hit = _GATE_CACHE.get(key)
        if hit is not None:
            _GATE_CACHE.move_to_end(key)
            return copy.deepcopy(hit)
    findings = _run_gates(root, name, stop_id, state, allow_violation)
    if key is not None:
        _GATE_CACHE[key] = copy.deepcopy(findings)
        _GATE_CACHE.move_to_end(key)
        while len(_GATE_CACHE) > _GATE_CACHE_MAX:
            _GATE_CACHE.popitem(last=False)
    return findings


def _stamp(path):
    if not os.path.exists(path):
        return None
    st = os.stat(path)
    return (st.st_mtime_ns, st.st_size)


def _tree_stamp(base):
    if not os.path.isdir(base):
        return "-"
    parts = []
    for dirpath, dirnames, files in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
        for fn in sorted(files):
            path = os.path.join(dirpath, fn)
            hit = _stamp(path)
            if hit is None:
                continue
            parts.append("%s|%d|%d" % (os.path.relpath(path, base), hit[0], hit[1]))
    return hashlib.sha1("\n".join(parts).encode("utf-8")).hexdigest()[:16]


def _gate_cache_key(root, name, stop_id, state, allow_violation):
    try:
        sid = int(stop_id)
    except (TypeError, ValueError):
        return None
    try:
        digest = hashlib.sha1(json.dumps(state, sort_keys=True, ensure_ascii=False,
                                         default=str).encode("utf-8")).hexdigest()
    except (TypeError, ValueError):
        return None
    return (os.path.abspath(root), name, sid, bool(allow_violation), digest,
            flow.model_stamp(), _tree_stamp(sys_dir(root, name)))


def _run_gates(root, name, stop_id, state, allow_violation=False):
    model = flow.load()
    stop = model["by_id"].get(int(stop_id))
    if stop is None:
        return [_finding("stop", "", "没有停点 %s" % stop_id)]
    base = sys_dir(root, name)
    findings = []
    for gate in stop.get("gates") or []:
        checker = GATES.get(gate)
        if checker is None:
            findings.append(_finding("model", str(gate),
                                     "未注册的闸门名 %r：flow_model.yaml 的 gates 必须在 "
                                     "gates/run.py 的注册表里（fail-closed）" % gate))
            continue
        findings.extend(checker(root, name, stop, state, base))
    findings = _without_waivers(findings, state)
    # 已完成产物被改动：唯一出路是退回重推，不走豁免。
    from framework.engine import stale_message, stale_stops
    stale = stale_stops(root, name, state, skip=stop["id"])
    if stale:
        findings.append(_finding("fingerprint", ",".join(str(sid) for sid in stale),
                                 stale_message(name, stale)))
    return findings


def _without_waivers(findings, state):
    known = set()
    for rows in (state.get("decisions") or {}).values():
        for row in rows:
            if not row.get("withdrawn"):
                known.add(row.get("id"))
    kept = []
    for item in findings:
        if any(w.get("rule") == item.get("rule") and w.get("where") == item.get("where")
               and w.get("decision") in known for w in state.get("waivers") or []):
            continue
        kept.append(item)
    return kept
