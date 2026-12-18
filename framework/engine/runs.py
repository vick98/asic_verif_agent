# 作者：vick
# 邮箱：ykun@yk9811.com

"""工具运行记录、输入摘要与参考数据登记（验证框架）。"""

import contextlib
import hashlib
import os
import tempfile
import xml.etree.ElementTree as ET

from framework.state import record_event, state_txn, sys_dir
from framework.engine.runtime import EngineError, _path_digest, current_handoff_rel
from framework.engine.runtime import current_time as now

# 全量口径认可的 stage 取值：缺字段（full 档与全部历史记录）按 full 计。
FULL_STAGES = ("", "full")


def is_full_stage(run):
    """该运行记录是否属全量口径（V13/回归判据统计用）。

    轻运行档（stage=compile/elaborate/list）同样记 R 号，但不算全量证据：
    判据统计显式跳过 stage≠full 的记录（轻运行档记 R 号并带 stage 标记，
    不计入 V13 全量判据统计）。
    """
    return ((run.get("scope") or {}).get("stage") or "full") in FULL_STAGES


def latest_run(state, capability="", scenario=""):
    """按能力及可选场景取最新运行，不再把任意 sim 当成全量回归。"""
    for run in reversed(state.get("runs") or []):
        if capability and run.get("capability") != capability:
            continue
        if scenario and (run.get("scope") or {}).get("scenario") != scenario:
            continue
        return run
    return None


def latest_full_regression(state):
    """最新系统级全量回归：scenario=sys、不带 tc，且 stage 是全量口径。

    轻运行档（stage=compile/elaborate/list）显式跳过，否则一次只编译/只列
    清单的轻运行会把真正的全量回归挡在闸门后面。
    """
    for run in reversed(state.get("runs") or []):
        if run.get("capability") != "sim":
            continue
        scope = run.get("scope") or {}
        if scope.get("scenario") == "sys" and not scope.get("tc") and is_full_stage(run):
            return run
    return None

# 能力 → 输入目录集。目录相对验证实例；不存在时按空摘要计。
CAPABILITY_INPUTS = {
    "sim": ("testbench", "model", "input/handoff"),
    "selftest": ("testbench", "model", "input/handoff"),
    "coverage": ("testbench", "model", "cov_doc", "input/handoff"),
    "gls": ("testbench", "model", "input/handoff", "netlist", "sdc"),
    "lint": ("testbench",),
}


def register_golden(root, name, data, gen, inputs):
    """登记参考数据：产物路径、生成脚本、输入清单与产物摘要。返回 G 号。"""
    from framework.state import golden_add
    data = str(data or "").strip()
    gen = str(gen or "").strip()
    paths = [str(item).strip() for item in (inputs or []) if str(item).strip()]
    base = sys_dir(root, name)
    if not data.startswith("testbench/"):
        raise EngineError("参考数据要放在 testbench/ 下（--data testbench/<dut>/data/<文件>），收到 %s" % data)
    if not os.path.isfile(os.path.join(base, data)):
        raise EngineError("参考数据不存在：%s" % data)
    if not os.path.isfile(os.path.join(base, gen)):
        raise EngineError("生成脚本不存在：%s" % gen)
    for rel in paths:
        if not os.path.exists(os.path.join(base, rel)):
            raise EngineError("生成输入不存在：%s" % rel)
    digest = _path_digest(root, name, data)
    with state_txn(root, name, cmd="golden_register") as state:
        gid = golden_add(state, data, gen, paths, digest)
        record_event(state, "参考数据登记", obj=gid,
                     evidence="产物 %s；生成脚本 %s；输入 %s；摘要 %s"
                              % (data, gen, "、".join(paths), digest[:12]))
    return gid


def _digest_folder(digest, base, folder):
    path = os.path.join(base, folder)
    if not os.path.isdir(path):
        return
    for dirpath, dirnames, files in os.walk(path):
        dirnames[:] = sorted(item for item in dirnames if item != "__pycache__")
        for fn in sorted(files):
            full = os.path.join(dirpath, fn)
            if not os.path.isfile(full):
                continue
            digest.update(os.path.relpath(full, base).replace(os.sep, "/").encode())
            with open(full, "rb") as fh:
                digest.update(fh.read())


def _digest_extra_file(digest, path):
    if not path or not os.path.isfile(path):
        return
    digest.update(os.path.abspath(path).encode())
    with open(path, "rb") as fh:
        digest.update(fh.read())


def case_set_digest(root, name, include_it=True):
    """当前 active 用例集摘要：用例文件 + 用例元数据（方案 §9.2）。

    - testbench/<dut>/tc/（include_it 时含迭代增量 tc/it/）；
    - 基础用例目录 vplan_doc/{sys}_case_catalog_base.yaml（参数矩阵/约束元数据
      变了，旧运行证据同样失效——用例不只是 .sv 文件）；
    - include_it 时再并入 case_iterations/ 的迭代元数据。

    运行记录带 scope.case_set；闸门把当前值与记录值比对——新增 active 用例或
    改用例元数据后，旧的 full regression 不再被视为当前全量。冒烟
    （scenario=smoke）只对基础用例集算摘要（include_it=False）。
    """
    import hashlib
    from framework.engine.runtime import _dut_name
    base = sys_dir(root, name)
    rel = "testbench/%s/tc" % _dut_name(root, name)
    path = os.path.join(base, rel)
    if not os.path.isdir(path):
        return ""
    digest = hashlib.sha256()

    def _hash_file(full):
        digest.update(os.path.relpath(full, base).replace(os.sep, "/").encode())
        with open(full, "rb") as fh:
            digest.update(fh.read())

    for dirpath, dirnames, files in os.walk(path):
        dirnames[:] = sorted(d for d in dirnames
                             if d != "__pycache__" and (include_it or d != "it"))
        for fn in sorted(files):
            full = os.path.join(dirpath, fn)
            if os.path.isfile(full):
                _hash_file(full)
    catalog = os.path.join(base, "vplan_doc",
                           "%s_case_catalog_base.yaml" % name)
    if os.path.isfile(catalog):
        _hash_file(catalog)
    if include_it:
        it_meta = os.path.join(base, "case_iterations")
        if os.path.isdir(it_meta):
            for dirpath, dirnames, files in os.walk(it_meta):
                dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
                for fn in sorted(files):
                    full = os.path.join(dirpath, fn)
                    if os.path.isfile(full):
                        _hash_file(full)
    return digest.hexdigest()[:16]


def inputs_digest(root, name, extra_paths=None, scenario="", module="", capability="",
                  netlist=""):
    """运行输入摘要：按 CAPABILITY_INPUTS 的目录集 + 附加路径 + 网表。"""
    digest = hashlib.sha256()
    base = sys_dir(root, name)
    for folder in CAPABILITY_INPUTS.get(capability, ("testbench", "input/handoff")):
        if folder == "input/handoff":
            folder = current_handoff_rel(root, name)
        if folder:
            _digest_folder(digest, base, folder)
    for extra in extra_paths or []:
        _digest_extra_file(digest, extra if os.path.isabs(extra) else os.path.join(root, extra))
    if netlist:
        _digest_extra_file(digest, netlist if os.path.isabs(netlist) else os.path.join(root, netlist))
    return digest.hexdigest()


def run_inputs_digest(root, name, run):
    scope = run.get("scope") or {}
    return inputs_digest(root, name, run.get("sdc_paths") or [],
                         scenario=scope.get("scenario") or "",
                         module=scope.get("module") or "",
                         capability=run.get("capability") or "",
                         netlist=scope.get("netlist") or "")


def file_evidence(root, name):
    """签核冻结五元组中的四个文件摘要；工具/UVM 版本保存在各运行记录里。"""
    current = current_handoff_rel(root, name)
    return {
        "rtl_netlist": _path_digest(root, name, current, exclude_later=False) if current else "",
        "tb": _path_digest(root, name, "testbench", exclude_later=False),
        "model": _path_digest(root, name, "model", exclude_later=False),
        "golden": _path_digest(root, name, "testbench/{dut}/data", exclude_later=False),
    }


def _short_summary(text):
    lines = []
    for line in (text or "").splitlines():
        if line.strip():
            lines.append(line[:200])
        if len(lines) == 5:
            break
    return "\n".join(lines)


def _coverage_basis(state, scope):
    scenario = scope.get("scenario") or "sys"
    module = scope.get("module") or ""
    fallback = ""
    for run in reversed(state.get("runs") or []):
        if run.get("capability") != "sim":
            continue
        rscope = run.get("scope") or {}
        if (rscope.get("scenario") or "sys") != scenario:
            continue
        if (rscope.get("module") or "") != module:
            continue
        if rscope.get("coverage"):
            return run.get("id") or ""
        if not fallback:
            fallback = run.get("id") or ""
    return fallback


def _junit_rel(name, record):
    """junit 派生物落点：跟随运行日志目录约定（<sys>/work/，pubip 是
    pub_code/work/<module>/），子目录 junit/ 按 R 号留档，互不覆盖。"""
    scope = record.get("scope") or {}
    if scope.get("scenario") == "pubip" and scope.get("module"):
        base = os.path.join("pub_code", "work", scope["module"])
    else:
        base = os.path.join(name, "work")
    return os.path.join(base, "junit", "%s.xml" % (record.get("id") or "run"))


def _junit_gen_command(name, record):
    """再生成命令串。写在 XML 处理指令里而不是注释里：XML 注释不允许出现
    连续连字符，命令的 --flag 会把注释截断。"""
    scope = record.get("scope") or {}
    argv = ["python3 script/framework.py run", record.get("capability") or "run",
            "--sys", name]
    if scope.get("scenario"):
        argv += ["--scenario", str(scope["scenario"])]
    if scope.get("module"):
        argv += ["--module", str(scope["module"])]
    if scope.get("tc"):
        argv += ["--tc", str(scope["tc"])]
    for seed in scope.get("seeds") or []:
        if seed:
            argv += ["--seed", str(seed)]
    if (scope.get("stage") or "full") not in FULL_STAGES:
        argv += ["--stage", str(scope["stage"])]
    for define in scope.get("defines") or []:
        argv += ["--define", str(define)]
    return " ".join(argv)


def _junit_testcases(record):
    """运行记录 → junit testcase 列表 [(name, message)]，message 非空即失败。

    sim 有逐 seed 统计（checks.seed_results，driver 的 SEED_RESULT 行）时按
    seed 拆 testcase，失败 message 优先取 SEED_CRASH 行；没有逐用例数据
    （其余能力、旧记录）整个运行算一条 testcase。junit 只是 R 号的派生
    视图，不做二次判读：逐 seed 判读以 R 号 checks 为准。
    """
    checks = record.get("checks") or {}
    capability = record.get("capability") or "run"
    status = record.get("status") or "error"
    seed_results = checks.get("seed_results")
    if capability == "sim" and isinstance(seed_results, dict) and seed_results:
        crashes = [str(item) for item in checks.get("crashes") or []]
        cases = []
        for seed in sorted(seed_results, key=str):
            failed = int((seed_results[seed] or {}).get("fail") or 0)
            message = ""
            if failed:
                hit = [item for item in crashes if str(seed) in item]
                message = "；".join(hit) or "RESULT FAIL ×%d（seed=%s）" % (failed, seed)
            cases.append(("seed=%s" % seed, message))
        return cases
    message = "" if status == "pass" else str(record.get("summary") or status)
    return [(capability, message)]


def _failure_clusters(record):
    """失败运行记录的聚类摘要。

    只在失败记录处最小接入：sim fail 运行按 checks 里的失败文本（逐 seed
    RESULT FAIL / SEED_CRASH 行，与 _junit_testcases 同口径）用纯函数算 top
    聚类挂进记录；通过运行、其他能力与旧记录不加字段。聚类只是失败排查的
    排序视图（先报 top 聚类再逐个排查），不改变 R 号证据制度。
    """
    if record.get("capability") != "sim" or record.get("status") != "fail":
        return []
    from framework.engine.clusters import cluster_failures
    checks = record.get("checks") or {}
    messages = [str(item) for item in checks.get("crashes") or []]
    seed_results = checks.get("seed_results")
    if isinstance(seed_results, dict) and seed_results:
        for seed in sorted(seed_results, key=str):
            if int((seed_results[seed] or {}).get("fail") or 0):
                messages.append("RESULT FAIL（seed=%s）" % seed)
    if not messages:
        # 没有逐 seed 失败文本的旧记录：整条摘要算一个失败（兼容）。
        messages = [str(record.get("summary") or "fail")]
    return cluster_failures(messages)


def _junit_xml(name, record):
    """R 号旁挂的 junit XML 文本。

    头部标"生成物，请勿手改"并给再生成命令；junit 只是 R 号证据的派生物，
    不参与判据统计、不替代 R 号（R 号证据制度不动）。testsuite 的 time 取
    运行记录的 elapsed_s（墙钟），逐 testcase 的耗时运行层未单独计量，留空。
    """
    capability = record.get("capability") or "run"
    scope = record.get("scope") or {}
    status = record.get("status") or "error"
    cases = _junit_testcases(record)
    suite = ET.Element("testsuite", {
        "name": "%s.%s" % (name, capability),
        "tests": str(len(cases)),
        "failures": str(sum(1 for _item, message in cases if message)),
        "errors": "1" if status == "error" else "0",
        "time": str(record.get("elapsed_s") or 0),
    })
    for case_name, message in cases:
        case = ET.SubElement(suite, "testcase", {
            "name": case_name,
            "classname": "%s:%s" % (capability, scope.get("scenario") or ""),
        })
        if message:
            tag = "error" if status == "error" else "failure"
            ET.SubElement(case, tag, {"message": message}).text = message
    head = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<!-- 生成物，请勿手改。 -->\n"
        "<!-- 来源：运行记录 %s（%s 台账），由 framework/engine/runs.py record_run "
        "在 R 号落盘后旁挂；junit 只是 R 号证据的派生物，"
        "不参与判据统计、不替代 R 号。 -->\n"
        "<?uvf-gen %s?>\n" % (record.get("id") or "", name, _junit_gen_command(name, record))
    )
    return head + ET.tostring(suite, encoding="unicode") + "\n"


def _atomic_write(path, text):
    """原子写派生物：同目录临时文件 + 替换，读方不会见到半截文件。"""
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    handle, tmp = tempfile.mkstemp(dir=folder, suffix=".tmp")
    replaced = False
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
        replaced = True
    finally:
        if not replaced:
            with contextlib.suppress(OSError):
                os.unlink(tmp)


def record_run(root, name, result):
    if result.get("status") == "dry_run":
        raise EngineError("dry-run 不记入运行记录")
    with state_txn(root, name, cmd="record_run") as state:
        state["seq"]["R"] = state["seq"].get("R", 0) + 1
        rid = "R%03d" % state["seq"]["R"]
        extras = result.get("sdc_paths") or []
        scope = dict(result.get("scope") or {})
        capability = result.get("capability") or ""
        if capability == "coverage" and not scope.get("based_on_sim"):
            scope["based_on_sim"] = _coverage_basis(state, scope)
        if capability in ("sim", "coverage"):
            # active 用例集摘要（方案 §9.2）：记录时算一份，闸门按当前值比对。
            # 冒烟只对基础用例集算（进阶增量不使基础冒烟证据失效）；coverage
            # 记录同样登记（最终覆盖率必须与最终回归同一 active 集）。
            scope.setdefault("case_set", case_set_digest(
                root, name, include_it=(scope.get("scenario") or "sys") != "smoke"))
        status = result.get("status") or "error"
        summary = result.get("summary", "")
        digest = result.get("inputs_digest") or inputs_digest(
            root, name, extras, scenario=scope.get("scenario") or "",
            module=scope.get("module") or "", capability=capability,
            netlist=scope.get("netlist") or "")
        pre = result.get("inputs_digest_pre")
        if pre and pre != digest:
            status = "error"
            summary = "输入在运行期间变更：运行开始前与拉回后的输入摘要不一致"
        record = {
            "id": rid,
            "time": now(),
            "capability": capability,
            "status": status,
            "summary": _short_summary(summary),
            "profile_id": result.get("profile_id", ""),
            "checks": result.get("checks") or {},
            "scope": scope,
            "artifacts": list(result.get("artifacts") or []),
            "sdc_paths": list(extras),
            "inputs_digest": digest,
            "evidence": dict(file_evidence(root, name),
                             tool_versions=(result.get("checks") or {}).get("tool_versions") or {}),
            "note": result.get("note", ""),
        }
        if result.get("waves") is not None:
            record["waves"] = list(result["waves"])
        if result.get("elapsed_s") is not None:
            # 墙钟耗时（profile_run 计量）：junit 派生物的 testsuite time 用。
            record["elapsed_s"] = result["elapsed_s"]
        # junit 旁挂：R 号落盘后派生一份 junit
        # XML 供外部 CI 看板，登记进 artifacts；旁挂失败不阻断 R 号本身，
        # 差异写进 note——R 号证据制度不动，junit 只是派生物。
        # result 带 no_junit 标记时跳过（CLI 的 --no-junit 开关走这里）。
        if not result.get("no_junit"):
            try:
                junit_rel = _junit_rel(name, record)
                _atomic_write(os.path.join(root, junit_rel), _junit_xml(name, record))
                record["artifacts"].append(junit_rel.replace(os.sep, "/"))
            except OSError as exc:
                note = "junit 旁挂失败：%s" % exc
                record["note"] = ("%s；%s" % (record["note"], note)) if record.get("note") else note
        # 失败签名聚类：失败 sim 运行挂 top 聚类
        # 摘要；通过运行不加字段，旧记录无该字段照常工作。
        failure_clusters = _failure_clusters(record)
        if failure_clusters:
            record["failure_clusters"] = failure_clusters
        state["runs"].append(record)
        record_event(state, "运行记录", obj=rid, evidence="%s %s" % (capability, status))
    return rid
