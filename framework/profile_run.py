# 作者：vick
# 邮箱：ykun@yk9811.com

"""按 toolchain/active 加载剖面 driver。框架不写死工具命令。"""

import contextlib
import datetime
import fcntl
import importlib.util
import inspect
import json
import os
import re
import shlex
import signal
import subprocess
import tempfile
import time

import yaml

from framework.paths import project_root

FOLDER = {"lint": "lint", "coverage": "coverage", "gls": "gls", "sim": "work"}
KEEP_SUFFIX = (".rpt", ".log", ".v", ".sv", ".sdc", ".ddc", ".txt")
# --define 只接受标识符或 标识符=值；值不含空白与 shell 元字符——
# 远端脚本把这些宏拼进 bash -s，放开字符就是远端注入口。
DEFINE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(=[A-Za-z0-9_+\-.:]*)?$")


def _validated_defines(req):
    defines = [str(item).strip() for item in (req.get("defines") or []) if str(item).strip()]
    for item in defines:
        if not DEFINE_RE.match(item):
            raise ValueError(
                "--define 只接受标识符或 标识符=值（值不含空白与 shell 元字符）：%r" % item)
    return defines


def active_name():
    path = os.path.join(project_root(), "toolchain", "active")
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    except FileNotFoundError as exc:
        raise FileNotFoundError(
            "读不到 toolchain/active：先跑 doctor 或创建该文件"
            "（内容为剖面名，如 wsl_eda_verif）") from exc


def load_profile():
    name = active_name()
    path = os.path.join(project_root(), "toolchain", "profiles", name, "profile.yaml")
    if not os.path.isfile(path):
        raise FileNotFoundError("剖面不存在：toolchain/profiles/%s（改 toolchain/active）" % name)
    with open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    data["id"] = data.get("id") or name
    data["_dir"] = os.path.dirname(path)
    if not data.get("local_root"):
        data["local_root"] = project_root()
    return data


def _driver(profile, filename):
    path = os.path.join(profile["_dir"], "drivers", filename)
    if not os.path.isfile(path):
        return None
    spec = importlib.util.spec_from_file_location("profile_%s" % filename[:-3], path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_state(sys_name):
    if not sys_name:
        return {}
    try:
        from framework.state import load_state
        return load_state(project_root(), sys_name)
    except FileNotFoundError as exc:
        del exc
        return {}


def judge(capability, checks, profile=None, sys_root="", state=None, scope=None):
    """只根据结构化 checks 判定。厂商日志格式留在剖面 driver。

    scope 缺省 None 保持历史口径（coverage 按最终阈值判）；显式传入 scope 时按
    方案 §9.3 分离中间收集与最终准出：coverage 且非 final 的收集只查指标存在、
    数字合法与"非法下调阈值无豁免"（COV），不比较最终阈值——中间迭代允许
    覆盖率低于最终阈值，阈值准出只发生在 final 收集。
    """
    checks = checks or {}
    if checks.get("wall_timeout") or checks.get("compile_error") or checks.get("compiler_error"):
        return "error"
    if capability == "sim":
        if checks.get("sim_crash"):
            return "error"
        if checks.get("list_only"):
            # list 档不执行任何工具（轻运行档）：只列"将执行的
            # 用例×seed"清单，清单非空即 pass；枚举不到判 error（说明 tc 枚举
            # 口径失效，应改用 full 档实跑暴露问题）。
            return "pass" if checks.get("planned_cases") else "error"
        if checks.get("compile_only"):
            # 只编译的仿真没有 RESULT 行，判据就是编译过没过。
            return "pass"
        if checks.get("seeds_failed") or checks.get("result_fail"):
            return "fail"
        if checks.get("result_pass"):
            return "pass"
        return "error"
    if capability == "lint":
        if "errors" not in checks:
            return "error"
        if checks.get("errors"):
            return "fail"
        return "pass"
    if capability == "coverage":
        from framework.coverage import audit
        live = {row.get("id") for rows in ((state or {}).get("decisions") or {}).values()
                for row in rows if not row.get("withdrawn")}
        waivers = [item for item in (state or {}).get("waivers") or [] if item.get("decision") in live]
        limits, unwaived = audit(profile or {}, sys_root=sys_root, waivers=waivers)
        if unwaived:
            checks["cov_unwaived"] = ["%s=%s 低于默认 %s" % (key, value, default)
                                      for key, value, default in unwaived]
            return "fail"
        # scope 缺省按最终口径（历史语义不变）；显式非 final 的收集只查指标存在
        # 与合法，不比较最终阈值（中间收集与最终准出分离，方案 §9.3）。
        final = True if scope is None else bool(scope.get("final"))
        for key in ("line", "cond", "fsm", "tgl", "func"):
            if key not in checks:
                return "error"
            value = checks[key]
            if isinstance(value, str) and value.strip().lower() == "na":
                continue
            try:
                numeric = float(value)
            except (TypeError, ValueError) as exc:
                del exc
                return "error"
            if final and numeric < float(limits[key]):
                return "fail"
        return "pass"
    if capability == "synth":
        if checks.get("no_clock"):
            return "error"
        for key in ("errors", "latches", "setup_wns", "setup_violations", "area"):
            if key not in checks:
                return "error"
        try:
            setup_wns = float(checks["setup_wns"])
        except (TypeError, ValueError) as exc:
            del exc  # driver 报上来的脏值（如 "N/A"）：判 error，不崩栈
            return "error"
        if checks["errors"] or checks["latches"] or checks["setup_violations"] or setup_wns < 0:
            return "fail"
        return "pass"
    if capability == "sta":
        if checks.get("tool_error") or checks.get("unconstrained") or checks.get("no_clock"):
            return "error"
        corners = checks.get("corners") or []
        if not corners:
            return "error"
        for corner in corners:
            for key in ("setup_wns", "hold_wns", "setup_violations", "hold_violations"):
                if key not in corner:
                    return "error"
            try:
                setup_wns = float(corner["setup_wns"])
                hold_wns = float(corner["hold_wns"])
            except (TypeError, ValueError) as exc:
                del exc  # 同上：脏值落 error 判定，不崩栈
                return "error"
            if (setup_wns < 0 or hold_wns < 0
                    or corner["setup_violations"] or corner["hold_violations"]):
                return "fail"
        return "pass"
    return "error"


def _conclusion(capability, status):
    return "%s %s" % (capability, status)


def _mirror_path(profile, path):
    """本地路径 → 远端镜像路径。工具在远端执行，拿到本地路径找不到文件。"""
    if not path:
        return ""
    local = (profile.get("local_root") or "").rstrip("/")
    mirror = profile["mirror_root"].rstrip("/")
    absolute = path if os.path.isabs(path) else os.path.join(local, path)
    inside = os.path.relpath(absolute, local)
    if inside.startswith(".."):
        return path
    return "%s/%s" % (mirror, inside.replace(os.sep, "/"))


def _sdc_has_clock(path):
    """SDC 是否至少有一条 create_clock。文件不存在时返回 None，交给工具判。"""
    if not path or not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    return re.search(r"(?m)^\s*create_clock\b", text) is not None


def _sys_platforms(sys_name):
    """sys 场景该数哪些平台：`testbench/<sys>_tb.f` 实际引用的那个（T3）。

    子系统同时有模块级平台时，把它们的用例算进全量回归的期望值会把
    “跑全了”判成“没跑全”。清单不在时返回 None，维持按全部平台统计。
    """
    if not sys_name:
        return None
    from framework.gates.tc import referenced_platforms
    path = os.path.join(project_root(), sys_name, "testbench", "%s_tb.f" % sys_name)
    return referenced_platforms(path)


def _tc_all_cases(sys_name, module, scenario="sys"):
    """tc_all 枚举用例数。子系统自己的 testbench 里没有平台时，退到
    `pub_code/testbench/<module>`（pubip 场景的 TB 根目录，见 tc 闸门的三种平台根目录）。

    迭代口径（方案 §9.2）：scenario=smoke 枚举基础用例集（tc/ 根）；其余场景
    （sys 等 active 集）把迭代增量目录 tc/it/ 一并计入。
    """
    from framework.gates.tc import case_count
    root = project_root()
    include_it = scenario != "smoke"
    only = _sys_platforms(sys_name) if (scenario == "sys" and not module) else None
    total = case_count(os.path.join(root, sys_name), module or "", only=only,
                       include_it=include_it)
    if total or only is not None:
        return total
    if module and os.path.isdir(os.path.join(root, "pub_code", "testbench", module)):
        return case_count(os.path.join(root, "pub_code"), module, include_it=include_it)
    return total


def _regression_expectation(sys_name, module, req, checks):
    """行 10 的全量回归口径：用例覆盖证据要等于 tc_all 枚举用例数 × seed 数。

    证据优先用 driver 报的 `cases_run`（本平台 TB 每个用例打一行 `[CASE_END]`）；
    driver 报不出用例数时，退回按 RESULT 行数核对（每用例一行 RESULT 的 TB）。
    只看 RESULT 行数会把“每个 seed 汇总一行 RESULT”的真实 TB 误判成没跑全。
    """
    seeds = [item for item in (req.get("seeds") or []) if item]
    if not seeds:
        seeds = [req.get("seed") or ""]
    out = {"seeds": len(seeds)}
    if not sys_name:
        return out
    cases = _tc_all_cases(sys_name, module, req.get("scenario") or "sys")
    expected = cases * len(seeds)
    out["tc_all_cases"] = cases
    out["expected_results"] = expected
    observed = int(checks.get("cases_run") or 0)
    if observed:
        out["observed_cases"] = observed
        out["cases_source"] = "cases"
        covered = observed == expected
    else:
        out["observed_cases"] = int(checks.get("result_pass") or 0)
        out["cases_source"] = "results"
        covered = int(checks.get("result_pass") or 0) == expected
    ok = (cases > 0
          and covered
          and not checks.get("sim_crash")
          and not checks.get("result_fail")
          and int(checks.get("seeds_failed") or 0) == 0)
    out["full_regression"] = 1 if ok else 0
    return out


def _tool_versions(checks):
    """运行记录里的工具版本：能力 → 版本串。

    版本串来自剖面 driver 的 parse 从脚本开头那行 `TOOL_VERSION` 里取的值；这里只把
    形状收口（dict、键值都是非空字符串），免得半截数据进 state.json。没取到（旧剖面、
    工具不在 PATH 上）时返回空表，调用方就不要写这个字段。
    """
    raw = (checks or {}).get("tool_versions")
    if not isinstance(raw, dict):
        return {}
    return {str(key).strip(): str(value).strip()
            for key, value in raw.items() if str(value).strip()}


def _record_tool_versions(profile, checks):
    """工具实测版本之外，补上剖面声明的 UVM 版本，供签核五元组核验。"""
    versions = _tool_versions(checks)
    uvm = str((profile.get("uvm") or {}).get("version") or "").strip()
    if uvm and not any(str(key).lower() == "uvm" for key in versions):
        versions["uvm"] = uvm
    if versions:
        checks["tool_versions"] = versions


def _version_note(profile, capability, checks):
    """实测工具版本与剖面 expect_versions 的比对（只提示不阻断）。

    expect_versions 是「能力 → 期望版本里应出现的片段」：实测版本串含该片段即算一致。
    剖面没声明期望值时不提示；声明了却没取到版本、或对不上，都返回一句 note 说明，
    由运行记录带给 tick，status 与闸门判据不受影响。
    """
    expected = (profile.get("expect_versions") or {}).get(capability)
    if not expected:
        return ""
    got = _tool_versions(checks).get(capability) or ""
    if not got:
        return "%s 没取到工具版本，无法核对 expect_versions（期望含 %s）" % (capability, expected)
    if str(expected) in got:
        return ""
    return "%s 的工具版本与 expect_versions 不一致：期望含 %s，实测 %s" % (
        capability, expected, got)


def _pre_run_digest(capability, sys_name, scenario="", module="",
                    extra_paths=None, netlist=""):
    """rsync 之前算一次输入摘要，作为"运行期间输入未变"的基线。

    输入集按能力分（engine.CAPABILITY_INPUTS）。没有子系统名时不设基线，
    record_run 也就不做前后比对。
    """
    if not sys_name:
        return None
    from framework.engine import inputs_digest
    return inputs_digest(project_root(), sys_name, list(extra_paths or []),
                         scenario=scenario, module=module,
                         capability=capability, netlist=netlist)


def _pre_lint_module_digests(local_root, sys_name, rtl):
    """lint 在编译前按模块算摘要（module_digests 的前基线）。"""
    if not sys_name:
        return {}
    from framework.engine import module_digest
    base = os.path.join(local_root, sys_name)
    return {mod: module_digest(base, mod)
            for mod in _lint_modules(local_root, sys_name, rtl)}


@contextlib.contextmanager
def _workdir_lock(local_root, sys_name, scenario, module):
    """同一 (sys, scenario, module) 的工作目录本地串行，防止并行派工
    互相覆盖远端 `<sys>/work` 里的 simv 与波形文件。

    锁文件 `<sys>/.run.lock.<scenario>.<module>`，fcntl.flock 排他。锁只在本机
    profile_run 这一层；不要挪进 state_txn 事务体——同进程对同一把锁重复加锁
    会自死锁（见 framework/state.py 的 docstring）。
    """
    base = os.path.join(local_root, sys_name or "pub_code")
    os.makedirs(base, exist_ok=True)
    path = os.path.join(base, ".run.lock.%s.%s" % (scenario or "sys", module or ""))
    info = {"file": os.path.relpath(path, local_root).replace(os.sep, "/"),
            "waited_s": 0.0}
    fh = open(path, "a+")
    start = time.monotonic()
    try:
        fcntl.flock(fh, fcntl.LOCK_EX)
        info["waited_s"] = round(time.monotonic() - start, 3)
        yield info
    finally:
        fcntl.flock(fh, fcntl.LOCK_UN)
        fh.close()


def _note_lock(sys_name, info):
    """锁出现等待（有并行派工）时写一条事件进子系统台账；没有台账时跳过。"""
    if not sys_name or not info.get("waited_s"):
        return
    try:
        from framework.state import record_event, state_txn
        with state_txn(project_root(), sys_name, cmd="run_lock") as state:
            record_event(state, "运行锁", obj=info["file"],
                         evidence="等待 %.1fs 后串行执行" % info["waited_s"])
    except (OSError, FileNotFoundError):
        pass


def _decode(chunk):
    """子进程输出统一成 str（超时异常里的 stdout/stderr 可能是 bytes 或 None）。"""
    if chunk is None:
        return ""
    if isinstance(chunk, bytes):
        return chunk.decode("utf-8", "replace")
    return str(chunk)


def _local_products(profile, sys_name, capability, scope, paths):
    """产物清单：运行前算好的日志路径 + 本地工作目录里的报告。"""
    paths = list(paths or [])
    scope = scope or {}
    if not sys_name:
        return sorted(set(paths))
    if (capability in ("sim", "coverage") and scope.get("scenario") == "pubip"
            and scope.get("module")):
        # pubip 产物落 pub_code/work/<module>/，不混进子系统台账。
        base = os.path.join(profile["local_root"], "pub_code", "work", scope["module"])
    else:
        base = os.path.join(profile["local_root"], sys_name, FOLDER.get(capability, "work"))
    if os.path.isdir(base):
        for dirpath, dirnames, files in os.walk(base):
            dirnames[:] = [item for item in dirnames if item != "__pycache__"]
            for fn in sorted(files):
                if not fn.endswith(KEEP_SUFFIX):
                    continue
                rel = os.path.relpath(os.path.join(dirpath, fn), profile["local_root"])
                paths.append(rel.replace(os.sep, "/"))
    return sorted(set(paths))


class Transport:
    """运行层与执行主机之间的唯一通道（契约见 toolchain/CONTRACT.md）。

    driver 只把工具命令拼成脚本；Transport 把脚本送到主机、把输出与产物拿回
    本地。`run_sim` / `run_other` 因此只剩"组装请求 → 解析 → 判定 → 记录"，
    不再各写一份"同步 → 工作目录锁 → ssh 执行 → 回拉"。

    三个必需成员：
      sync()                 把本地工作树同步到执行主机；本机执行是空操作。
      execute(script, wall)  在主机上执行脚本，返回 (log, returncode)。
      pull(paths)            把主机产物收回本地，返回本地产物清单。

    运行层只用 run()/preview()/waves()：run() 是"同步 → 执行 → 回拉"整段，
    全程持同一把工作目录锁；preview() 给 dry_run 用；waves() 给运行记录用。
    """

    name = ""

    def __init__(self, profile, driver, sys_name="", capability="", scenario="sys",
                 module="", scope=None):
        self.profile = profile
        self.driver = driver
        self.sys_name = sys_name or ""
        self.capability = capability or ""
        self.scenario = scenario or "sys"
        self.module = module or ""
        self.scope = scope or {}

    def sync(self):
        raise NotImplementedError

    def execute(self, script, wall=0):
        raise NotImplementedError

    def pull(self, paths=()):
        """默认：产物已经在本机（本机执行），只把清单归一。"""
        return _local_products(self.profile, self.sys_name, self.capability,
                               self.scope, paths)

    def run(self, script, wall=0, sync=True):
        """同步 → 执行 → 回拉，整段在一把工作目录锁里做完。

        回拉必须在锁内：放到锁外的话，并行派工的下一次运行会先覆盖主机上的
        工作目录，这次运行拉回的就是别人的半成品。返回
        (log, returncode, artifacts, lock, error)，error 非空表示同步失败。
        """
        with _workdir_lock(self.profile["local_root"], self.sys_name,
                           self.scenario, self.module) as lock:
            _note_lock(self.sys_name, lock)
            if sync and not self.sync():
                return "", 0, [], lock, "同步失败"
            log, returncode = self.execute(script, wall)
            artifacts = self.pull([])
            return log, returncode, artifacts, lock, ""

    def preview(self, script, sync=True):
        """dry_run 要打印的"将要执行什么"；本机执行只有脚本本身。"""
        del sync
        return script

    def waves(self, wave):
        """这次仿真写出的波形路径；执行不落本机工作目录时为空。"""
        del wave
        return []


class SshTransport(Transport):
    """远端执行：rsync 同步 → ssh bash -s → rsync 回拉。"""

    name = "ssh"

    def sync(self):
        proc = subprocess.run(self.driver.rsync_line(self.profile), shell=True,
                              capture_output=True, text=True, errors="replace")
        return proc.returncode == 0

    def execute(self, script, wall=0):
        # 远端的墙钟上限由脚本自己落实（超时回 124），这里不再套一层。
        del wall
        # ssh 会话参数（审查项：ssh 卡死/半死连接不退出）：
        #   ConnectTimeout=10       TCP 建连 10s 内失败，不无限等；
        #   ServerAliveInterval=15  每 15s 探活，链路死了及时报错；
        #   BatchMode=yes           不进入交互等密码/口令。本框架剖面约定走 ssh
        #                           密钥（profile.yaml 的 ssh_alias）；密码认证的
        #                           主机在 BatchMode 下会直接认证失败而不是挂住。
        # profile.yaml 目前没有 ssh 选项开关，这三项常开；若将来出现密码认证
        # 剖面，再在剖面里加选项机制关掉 BatchMode（见 toolchain/CONTRACT.md）。
        proc = subprocess.run(
            ["ssh", "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=15",
             "-o", "BatchMode=yes", self.profile["ssh_alias"], "bash -s"],
            input=script, capture_output=True, text=True, errors="replace")
        return (proc.stdout or "") + (proc.stderr or ""), proc.returncode

    def pull(self, paths=()):
        if not self.sys_name or not hasattr(self.driver, "pull_line"):
            return sorted(set(str(item) for item in (paths or []) if item))
        subprocess.run(self.driver.pull_line(self.profile, self.sys_name,
                                             self.capability, self.scope),
                       shell=True, capture_output=True, text=True, errors="replace")
        return super().pull(paths)

    def preview(self, script, sync=True):
        line = "" if not sync else self.driver.rsync_line(self.profile) + "\n"
        return line + script

    def waves(self, wave):
        return _remote_waves(self.profile, self.scenario, self.sys_name,
                             self.module, wave)


class LocalTransport(Transport):
    """本机执行：本地工作树就是执行目录，不同步、也不回拉。"""

    name = "local"

    def sync(self):
        return True

    def execute(self, script, wall=0):
        """在本机跑脚本；wall 是墙钟上限，超时按远端 timeout 的口径回 124。

        start_new_session=True 让脚本自成进程组（新会话）：超时后 os.killpg
        连孙进程（simv、编译器之类工具进程）一起收掉，不再留孤儿继续占
        CPU 或写工作目录。
        """
        proc = subprocess.Popen(
            ["bash", "-s"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, errors="replace",
            cwd=self.profile["local_root"], start_new_session=True)
        try:
            out, err = proc.communicate(input=script, timeout=wall or None)
        except subprocess.TimeoutExpired:
            # 先杀整组再补一次 communicate：孙进程随组结束，缓冲里的输出照常收回。
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            out, err = proc.communicate()
            return _decode(out) + _decode(err) + "\nWALL_TIMEOUT\n", 124
        return (out or "") + (err or ""), proc.returncode


TRANSPORT_TYPES = {"ssh": SshTransport, "local": LocalTransport}


def make_transport(profile, driver, sys_name="", capability="", scenario="sys",
                   module="", scope=None):
    """按剖面的 transport 字段选执行通道（取值见 toolchain/CONTRACT.md）。

    旧剖面没有这个字段时按 ssh 处理；取值不在表里抛 ValueError，运行层把它
    翻成 error 运行记录，不让 `run` 崩在 traceback 上。
    """
    name = str(profile.get("transport") or "").strip() or "ssh"
    kind = TRANSPORT_TYPES.get(name)
    if kind is None:
        raise ValueError("未知 transport：%s（本框架支持 %s）"
                         % (name, "、".join(sorted(TRANSPORT_TYPES))))
    return kind(profile, driver, sys_name=sys_name, capability=capability,
                scenario=scenario, module=module, scope=scope)


def _open_transport(profile, driver, sys_name, capability, scenario, module, scope):
    """构造执行通道；剖面声明了未知 transport 时把错误摘要交回调用方。"""
    try:
        return make_transport(profile, driver, sys_name=sys_name, capability=capability,
                              scenario=scenario, module=module, scope=scope), ""
    except ValueError as exc:
        return None, str(exc)


def _remote_waves(profile, scenario, sys_name, module, wave):
    """这次仿真写出的远端波形路径列表（运行记录的 `waves` 字段）。

    波形由 TB 的 TB_DUMP_FSDB / TB_WAVE_EN 宏落在远端工作目录，文件名
    `<TB_DUMP_TAG>_case<N>.fsdb`（VCD 同规则 .vcd，见 tb_uvm_common/uvm_tb_define.svh
    与 dbg 的搜索口径）。工作目录按 eda_mcp.wave_dirs 的两级布局并集逐个列
    （sim driver 实际把 sys 场景的工作目录定到 `<sys>/work/<dut>/`，旧布局是
    `<sys>/work/`）；pull 的排除表里有 `*.fsdb`/`*.vcd`，波形不回拉，所以这里
    只有远端路径、没有本地路径；dbg 读波形时按路径精确匹配这条运行记录判新鲜度。
    列不出（wave=off、没有 --sys、远端目录里没有波形或 ssh 失败）返回 []。
    """
    if wave not in ("fsdb", "vcd"):
        return []
    if not sys_name and not (scenario == "pubip" and module):
        return []
    from framework import eda_mcp
    suffix = ".fsdb" if wave == "fsdb" else ".vcd"
    paths = []
    for wd in eda_mcp.wave_dirs(profile, scenario, sys_name or "", module or ""):
        argv = eda_mcp.ssh_argv(profile, "ls -1 %s/*%s 2>/dev/null" % (shlex.quote(wd), suffix))
        proc = subprocess.run(argv, capture_output=True, text=True, errors="replace")
        if proc.returncode != 0:
            continue
        paths.extend(line.strip() for line in (proc.stdout or "").splitlines()
                     if line.strip().endswith(suffix))
    return sorted(set(paths))


SIM_STAGES = ("full", "compile", "elaborate", "list")


def _driver_takes_stage(drv):
    """剖面 driver 的 remote_script 是否声明了 stage 形参（或 **kwargs）。

    现行 driver 契约（toolchain/CONTRACT.md）没有 stage：不支持时运行层按
    现有形参回退，回退事实写进运行记录 note，不静默（见 run_sim）。
    """
    try:
        params = inspect.signature(drv.remote_script).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(p.kind is inspect.Parameter.VAR_KEYWORD or p.name == "stage"
               for p in params)


def _sim_script(drv, profile, req, stage, compile_only, defines):
    """拼仿真脚本：profile..module 按位置传，其余按关键字传，driver 侧
    形参顺序变化不再牵连这里；driver 支持 stage 形参时按档透传。"""
    kwargs = {
        "wave": req.get("wave") or "off",
        "coverage": bool(req.get("coverage")),
        "compile_only": compile_only,
        "tc": req.get("tc") or "",
        "seed": req.get("seed") or "",
        "seeds": req.get("seeds") or [],
        "wall": req.get("wall") or 3600,
        "timeout_us": req.get("timeout_us") or "",
        "defines": defines,
    }
    if stage != "full" and _driver_takes_stage(drv):
        kwargs["stage"] = stage
    return drv.remote_script(profile, req.get("scenario") or "sys",
                             req.get("sys") or "", req.get("module") or "", **kwargs)


def _parse_planned_cases(script):
    """list 档：从 driver 生成的脚本文本里解析将执行的 (test, seed) 计划。

    driver 契约里每个 (seed×test) 组合都会 echo 一行 TEST_RUN（见
    toolchain/profiles/*/drivers/sim.py）；list 档不执行脚本，只按这一约定
    提取计划清单。解析不出（别的剖面 driver 脚本形状不同）返回空表，
    调用方退回框架 tc 枚举口径（_framework_case_list）。
    """
    pairs = []
    for matched in re.finditer(r"TEST_RUN test=(\S+) seed=(\S+)", script or ""):
        pairs.append({"test": matched.group(1), "seed": matched.group(2)})
    return pairs


def _sim_log_dir(scenario, sys_name, module_name):
    """运行日志/派生物的落盘目录：与 run_sim 写 sim.log 的约定一致
    （pubip 落 pub_code/work/<module>/，不混进子系统台账）。"""
    if scenario == "pubip" and module_name:
        return os.path.join("pub_code", "work", module_name)
    return os.path.join(sys_name, "work") if sys_name else ""


def _sim_log_stem(defines):
    """日志文件名：带 define 的多变体互不覆盖（与 run_sim 原内联逻辑一致）。"""
    stem = "sim"
    if defines:
        stem += "_" + "_".join(item.replace("=", "_") for item in defines)
    return stem


def _collect_case_names(base, module_name, only, include_it=False):
    """枚举 testbench/ 下各平台的用例名：tc_list 的 CASE-ID 优先，
    否则 *_test.sv 文件名——与 framework/gates/tc.py case_count 同一口径。
    include_it=True 时把迭代增量目录 tc/it/ 一并枚举（active 集口径）。"""
    from framework.gates.common import read
    tb = os.path.join(base, "testbench")
    names = []
    if not os.path.isdir(tb):
        return names
    for platform in sorted(os.listdir(tb)):
        path = os.path.join(tb, platform)
        if not os.path.isdir(path):
            continue
        if module_name and platform != module_name:
            continue
        if only is not None and platform not in only:
            continue
        tc_dir = os.path.join(path, "tc")
        listed = []
        files = []
        scan_dirs = [tc_dir]
        it_dir = os.path.join(tc_dir, "it")
        if include_it and os.path.isdir(it_dir):
            scan_dirs.append(it_dir)
        for scan_dir in scan_dirs:
            for fn in sorted(os.listdir(scan_dir)):
                if fn.endswith("tc_list.svh"):
                    listed.extend(sorted(set(re.findall(
                        r"CASE-[A-Za-z0-9_]+-\d{3}(?:-\d+)?",
                        read(os.path.join(scan_dir, fn))))))
                elif fn.endswith("_test.sv"):
                    files.append(fn[:-len("_test.sv")])
        names.extend(listed or files)
    return list(dict.fromkeys(names))


def _framework_case_list(sys_name, module_name, scenario):
    """list 档的兜底用例清单：与全量回归判据 _tc_all_cases 同源的平台/目录
    选择（sys 场景按 <sys>_tb.f 引用的平台收窄，pubip 落 pub_code）。"""
    root = project_root()
    if scenario == "pubip" and module_name:
        return _collect_case_names(os.path.join(root, "pub_code"), module_name, None)
    only = _sys_platforms(sys_name) if scenario == "sys" and not module_name else None
    names = _collect_case_names(os.path.join(root, sys_name) if sys_name else root,
                                module_name, only, include_it=scenario != "smoke")
    if not names and module_name and os.path.isdir(
            os.path.join(root, "pub_code", "testbench", module_name)):
        names = _collect_case_names(os.path.join(root, "pub_code"), module_name, None,
                                    include_it=scenario != "smoke")
    return names


def _sim_list_result(profile, req, script, scenario, sys_name, module_name, defines):
    """list 档结果：不执行任何工具，产出"将执行的用例×seed"计划清单（W4）。

    清单优先从 driver 生成的脚本里解析（TEST_RUN 约定），解析不出退回框架
    tc 枚举口径；脚本文本照运行日志约定落 <sys>/work/sim_list.log 备查。
    """
    planned = _parse_planned_cases(script)
    if not planned:
        seed_list = ([item for item in (req.get("seeds") or []) if item]
                     or ([req.get("seed")] if req.get("seed") else [""]))
        planned = [{"test": name, "seed": str(seed or "0")}
                   for name in _framework_case_list(sys_name, module_name, scenario)
                   for seed in seed_list]
    checks = {
        "list_only": 1,
        "planned_cases": ["%s seed=%s" % (item["test"], item["seed"]) for item in planned],
        "planned_tests": sorted({item["test"] for item in planned}),
        "seeds_total": len({item["seed"] for item in planned}),
    }
    status = judge("sim", checks, profile, state=_load_state(sys_name))
    log_rel = _write_log(_sim_log_dir(scenario, sys_name, module_name), "sim_list", script)
    scope = {
        "scenario": scenario, "module": module_name,
        "tc": req.get("tc") or "",
        "seeds": sorted({item["seed"] for item in planned}),
        "defines": defines,
        # 轻运行档标记：判据统计按它跳过。
        "stage": "list",
    }
    if planned:
        lines = "\n".join(checks["planned_cases"])
        summary = "%s：list 档未执行仿真，将执行 %d 项（用例×seed）\n%s" % (
            _conclusion("sim", status), len(planned), lines)
    else:
        summary = "%s：list 档枚举不到将执行的用例" % _conclusion("sim", status)
    result = _result("sim", status, summary, profile, checks, list(log_rel), scope)
    result["elapsed_s"] = 0.0
    return result


# ---- 历史优先级调度（5 集合）-----------------------------------------------
# 出处：调度思路借鉴 VUnit test/runner.py 的 TestScheduler（上游开源代码可对照）。
# 数据全部来自已有 R 号运行记录
# （结果/耗时/seed + inputs_digest），不新增存储；调度只决定执行顺序与分片，
# 不改判据、不跳用例；受影响子集选择（--changed）需要用例↔依赖文件映射，
# 留待后续工作包。
SCHEDULE_SETS = ("失败且未修", "失败但依赖输入已更新", "无历史新用例",
                 "通过但依赖有更新", "稳定通过")
# 批次记录里 SEED_CRASH 行的形状：driver parse 产出 'seed=<s> <test> rc=<rc>'
#（test 缺失时是 'None'）；W4 测试与人工记录里也出现 'seed=<s> test=<t> rc=<rc>'，
# 两种都兼容。
CRASH_PAIR_RE = re.compile(r"seed=(\S+)\s+(?:test=)?(\S+)\s+rc=")


def sim_case_history(sys_name, tests, scenario="sys", module=""):
    """已有 R 号运行记录 → {(test, seed): {"status","weight","digest"}}。

    只取 sim 能力、全量口径（is_full_stage：轻运行档没有逐用例结果）、场景与
    module 对得上的记录；同一 (test, seed) 以较新的记录为准：
    - 带 tc 的记录：一对 (tc, seed) 一条，weight 用 elapsed_s 均摊（含编译
      墙钟，只作集合内排序与分片均衡的相对估计值）；
    - 无 tc 的批次记录：SEED_CRASH 行给得出失败对（status=fail）；
      full_regression=1 的批次整批全过，当前批次的 test 集合 × 该批 seeds 记
      pass，weight 按整批均摊。批次失败里没崩的用例对不出逐用例结论，不造
      数据——这些对保持无历史，落第③集。
    """
    from framework.engine.runs import is_full_stage
    state = _load_state(sys_name)
    entries = {}
    for run in state.get("runs") or []:
        if run.get("capability") != "sim":
            continue
        scope = run.get("scope") or {}
        if (scope.get("scenario") or "sys") != (scenario or "sys"):
            continue
        if (scope.get("module") or "") != (module or ""):
            continue
        if not is_full_stage(run):
            continue
        status_text = str(run.get("status") or "")
        if status_text == "unavailable":
            continue
        status = "pass" if status_text == "pass" else "fail"
        digest = str(run.get("inputs_digest") or "")
        elapsed = float(run.get("elapsed_s") or 0.0)
        checks = run.get("checks") or {}
        tc = str(scope.get("tc") or "")
        seeds = [str(item) for item in scope.get("seeds") or [] if str(item)]
        if tc:
            seed_list = seeds or [str(scope.get("seed") or "")]
            weight = elapsed / max(1, len(seed_list))
            for seed in seed_list:
                entries[(tc, seed)] = {"status": status, "weight": weight,
                                       "digest": digest}
            continue
        failed = []
        for item in checks.get("crashes") or []:
            matched = CRASH_PAIR_RE.search(str(item))
            if not matched:
                continue
            test = matched.group(2)
            if test and test != "None":
                failed.append((test, matched.group(1)))
        if failed:
            weight = elapsed / max(1, len(failed))
            for test, seed in failed:
                entries[(test, seed)] = {"status": "fail", "weight": weight,
                                         "digest": digest}
        if checks.get("full_regression"):
            batch_seeds = seeds or [""]
            weight = elapsed / max(1, (len(tests) if tests else 1) * len(batch_seeds))
            for test in (tests or [""]):
                for seed in batch_seeds:
                    entries[(test, seed)] = {"status": "pass", "weight": weight,
                                             "digest": digest}
    return entries


def schedule_pairs(pairs, history, current_digest="", shards=1):
    """5 集划分 + 集合内历史耗时降序 + "取最长补最短"分片（纯函数）。

    ①失败且未修（历史 inputs_digest == 当前摘要，修了没生效/没修）最先，
    ②失败但依赖输入已更新（大概率已修，重验优先）次之，③无历史新用例第三，
    ④通过但依赖有更新（可能被改坏）再次，⑤稳定通过最后；集合内按历史耗时
    降序（新用例与没有耗时的按现状枚举顺序稳定排序）。分片按耗时降序逐项
    放进当前最轻的分片（LPT：取最长补最短），分片内部再回到调度顺序——
    先炸先报在每片内保住。无历史时全部落第③集，输出顺序与现状枚举一致。
    """
    items = []
    for index, pair in enumerate(pairs or []):
        test = str(pair.get("test") or "")
        seed = str(pair.get("seed") or "")
        entry = (history or {}).get((test, seed))
        weight = float((entry or {}).get("weight") or 0.0)
        if entry is None:
            set_index = 2
        elif entry.get("status") == "pass":
            set_index = 3 if entry.get("digest") != current_digest else 4
        else:
            set_index = 0 if entry.get("digest") == current_digest else 1
        items.append({"test": test, "seed": seed, "set": set_index,
                      "weight": weight, "index": index})
    items.sort(key=lambda item: (item["set"], -item["weight"], item["index"]))
    per_seed = {}
    for item in items:
        info = per_seed.setdefault(item["seed"], {"set": item["set"],
                                                  "weight": 0.0,
                                                  "first": item["index"]})
        info["set"] = min(info["set"], item["set"])
        info["weight"] += item["weight"]
    seed_order = sorted(per_seed, key=lambda seed: (per_seed[seed]["set"],
                                                    -per_seed[seed]["weight"],
                                                    per_seed[seed]["first"]))
    count = max(1, min(int(shards or 1), max(1, len(items))))
    loads = [0.0] * count
    counts = [0] * count
    buckets = [[] for _ in range(count)]
    for item in sorted(items, key=lambda it: (-it["weight"], it["set"], it["index"])):
        # 取最长补最短：放进当前最轻的分片；负载并列时按片内件数轮转，
        # 零耗时（新用例）退化成均匀轮流分片，不会全挤进第一片。
        pick = min(range(count), key=lambda k: (loads[k], counts[k], k))
        buckets[pick].append(item)
        loads[pick] += item["weight"]
        counts[pick] += 1
    for bucket in buckets:
        bucket.sort(key=lambda it: (it["set"], -it["weight"], it["index"]))

    def keys(bucket):
        return ["%s seed=%s" % (item["test"], item["seed"]) for item in bucket]

    return {
        "sets": {str(index + 1): keys([item for item in items if item["set"] == index])
                 for index in range(len(SCHEDULE_SETS))},
        "order": keys(items),
        "seeds": seed_order,
        "shards": [keys(bucket) for bucket in buckets],
        "loads": [round(load, 3) for load in loads],
    }


def _schedule_batch(req, stage, compile_only, script, pre, scenario="sys", module=""):
    """多用例×多 seed 的 full 批次接 5 集历史优先级调度（W7 落点）。

    返回 {"seeds": 重排后的 seed 列表（未重排为 None）, "plan": 进运行记录的
    调度计划（未调度为 None）, "note": 一句话说明}。落点约束：
    - 只作用于 stage=full、不带 --tc 的批次：单用例、list 档、dry-run 与
      只编译档行为不变；
    - 脚本内的实际重排只到 seed 粒度——driver 契约里 tc 是单值、tests 由
      driver 按文件序枚举（toolchain/ 是红线），脚本本就按 seed 外层循环
      执行，pair 级顺序与分片作为调度计划进 checks.schedule，供分批派工与
      后续工作包消费；
    - 无历史记录（或没有 --sys）时不调度：全部落第③集、顺序等价现状，且
      不写 schedule 字段，运行记录与现状逐字节一致。
    """
    if stage != "full" or compile_only or req.get("tc") or not pre:
        return {}
    pairs = _parse_planned_cases(script)
    if not pairs:
        return {}
    batch_seeds = list(dict.fromkeys(item["seed"] for item in pairs))
    # 单 seed 批次脚本内没有可重排维度（driver 逐 seed 逐用例串行执行）。
    if len(batch_seeds) < 2 or any(not item for item in batch_seeds):
        return {}
    tests = list(dict.fromkeys(item["test"] for item in pairs))
    history = sim_case_history(req.get("sys") or "", tests,
                               scenario=scenario or "sys", module=module or "")
    if not history:
        return {}
    schedule = schedule_pairs(pairs, history, pre, shards=len(batch_seeds))
    original = [item for item in (req.get("seeds") or []) if item]
    reordered = schedule["seeds"] != original
    plan = {
        "scheduler": "w7_history_priority",
        "set_names": {str(index + 1): name
                      for index, name in enumerate(SCHEDULE_SETS)},
        "seeds": schedule["seeds"],
        "reordered": reordered,
        "sets": schedule["sets"],
        "shards": schedule["shards"],
        "shard_loads": schedule["loads"],
    }
    note = "W7 历史调度：%s；分片 %d 份（负载 %s）" % (
        ("seed 按优先级重排 %s" % "→".join(schedule["seeds"])) if reordered
        else "顺序与现状一致",
        len(schedule["shards"]), "/".join(str(load) for load in schedule["loads"]))
    return {"seeds": schedule["seeds"] if reordered else None,
            "plan": plan, "note": note}


def run_sim(req):
    profile = load_profile()
    if not (profile.get("tools") or {}).get("sim", {}).get("available"):
        return _result("sim", "unavailable", "当前剖面未提供仿真", profile)
    drv = _driver(profile, "sim.py")
    if drv is None:
        return _result("sim", "unavailable", "剖面缺少 drivers/sim.py", profile)
    scenario = req.get("scenario") or "sys"
    sys_name = req.get("sys") or ""
    module_name = req.get("module") or ""
    wall = req.get("wall") or 3600
    # 轻运行档：compile 只编译、elaborate 编译+
    # elaboration、list 只列将执行的用例清单，不跑仿真；full（缺省）行为不变。
    # 轻档同样记 R 号，但 scope 带 stage 标记，全量判据统计显式跳过
    # （见 framework/engine/runs.py 的 is_full_stage 与 latest_full_regression）。
    stage = str(req.get("stage") or "").strip() or "full"
    if stage not in SIM_STAGES:
        return _result("sim", "error", "--stage 只接受 %s（收到 %r）"
                       % ("、".join(SIM_STAGES), stage), profile)
    light = stage in ("compile", "elaborate")
    compile_only = bool(req.get("compile_only")) or light
    try:
        defines = _validated_defines(req)
        script = _sim_script(drv, profile, req, stage, compile_only, defines)
    except ValueError as exc:
        # driver 的输入白名单（--tc/--seed/…）拒绝了脏值：翻成 error 运行记录，
        # 不让 CLI 崩在 traceback 上。
        return _result("sim", "error", str(exc), profile)
    scope = {
        "scenario": scenario, "module": module_name,
        "tc": req.get("tc") or "",
        # 覆盖率记录要绑到带 --coverage 的那次仿真，标志得先记下来。
        "coverage": bool(req.get("coverage")),
        "compile_only": bool(req.get("compile_only")),
        "seeds": [item for item in (req.get("seeds") or []) if item] or [req.get("seed") or ""],
        # 变体宏进记录，闸门与复查能看到这次跑的是哪个变体。
        "defines": defines,
        # GLS 运行记录要绑网表/SDF，签核闸门按 scope 判断证据是否齐全。
        "netlist": req.get("netlist") or "",
        "sdf": req.get("sdf") or "",
        # 迭代口径（方案 §9.2）：本轮回归绑定的迭代号与"最终全量"标志。
        "iteration": str(req.get("iteration") or ""),
        "final": bool(req.get("final")),
    }
    if stage != "full":
        # 轻运行档标记：判据统计按它跳过。
        scope["stage"] = stage
    transport, error = _open_transport(profile, drv, sys_name, "sim", scenario,
                                       module_name, scope)
    if error:
        return _result("sim", "error", error, profile)
    sync = not req.get("no_sync")
    if req.get("dry_run"):
        return _result("sim", "dry_run", transport.preview(script, sync=sync), profile,
                       {"dry_run": True})
    if stage == "list":
        return _sim_list_result(profile, req, script, scenario, sys_name,
                                module_name, defines)
    # 同步之前先算输入摘要，拉回后由 record_run 再算一次比对。
    pre = _pre_run_digest("sim", sys_name, scenario, module_name)
    # 批次调度：多用例×多 seed 的 full 批次
    # 按历史优先级重排 seed 执行顺序（先炸先报），pair 级顺序与"取最长补最短"
    # 分片作为调度计划进 checks.schedule。单用例（--tc）、dry-run、list/轻档
    # 与无历史记录的批次行为不变。
    schedule = _schedule_batch(req, stage, compile_only, script, pre,
                               scenario, module_name)
    if schedule.get("seeds"):
        req = dict(req)
        req["seeds"] = schedule["seeds"]
        scope["seeds"] = list(schedule["seeds"])
        script = _sim_script(drv, profile, req, stage, compile_only, defines)
    started = time.monotonic()
    log, returncode, products, lock, error = transport.run(script, wall, sync=sync)
    elapsed = round(time.monotonic() - started, 3)
    if error:
        return _result("sim", "error", error, profile)
    checks = drv.parse("sim", log, "")
    # driver 的实测工具版本 + 剖面 UVM 版本进入冻结五元组。
    _record_tool_versions(profile, checks)
    if returncode == 124:
        checks["wall_timeout"] = 1
    if returncode == 2:
        checks["compile_error"] = 1
    if compile_only:
        # 只编译/只 elaborate 的轻运行没有 RESULT 行，判据就是编译过没过；
        # 也不套全量回归口径：它本就没有 RESULT 可数。
        checks["compile_only"] = 1
    else:
        checks.update(_regression_expectation(sys_name, module_name, req, checks))
    if schedule.get("plan"):
        # W7：调度计划进运行记录（只定顺序与分片，不改判据、不跳用例）。
        checks["schedule"] = schedule["plan"]
    status = judge("sim", checks, profile, state=_load_state(sys_name))
    note = _version_note(profile, "sim", checks)
    if schedule.get("note"):
        note = "%s；%s" % (note, schedule["note"]) if note else schedule["note"]
    if stage == "elaborate" and not _driver_takes_stage(drv):
        # 现行 driver 契约没有 stage 形参：elaborate 档按 compile_only 脚本执行
        #（VCS 单步编译已含 elaboration），分不出第二层就按第一层记（W4）。
        extra = ("剖面 driver 不支持 stage 形参，elaborate 档按 compile_only 脚本执行"
                 "（单步编译已含 elaboration）")
        note = "%s；%s" % (note, extra) if note else extra
    # pubip 的日志与 pull 落 pub_code/work/<module>/，不写 <sys>/work/sim.log
    # 盖掉子系统自己的仿真日志；日志名带 define，多变体互不覆盖。
    log_rel = _write_log(_sim_log_dir(scenario, sys_name, module_name),
                         _sim_log_stem(defines), log)
    artifacts = sorted(set(products) | set(log_rel))
    result = _result("sim", status, _conclusion("sim", status), profile, checks, artifacts, scope)
    result["lock"] = lock
    result["inputs_digest_pre"] = pre
    result["elapsed_s"] = elapsed
    if note:
        result["note"] = note
    # 带波形跑的仿真把远端波形路径记进运行记录（轻运行档与 compile_only 没有
    # 波形可列，不列——否则会把目录里上次运行留下的旧波形错挂到这条记录上）。
    if (req.get("wave") or "off") != "off" and not compile_only:
        result["waves"] = transport.waves(req.get("wave") or "off")
    return result


def run_other(capability, req):
    profile = load_profile()
    spec = (profile.get("tools") or {}).get(capability) or {}
    if not spec.get("available", False):
        return _result(capability, "unavailable", "当前剖面未提供 %s" % capability, profile)
    drv = _driver(profile, "eda.py")
    if drv is None:
        return _result(capability, "unavailable", "剖面缺少 drivers/eda.py", profile)
    sys_name = req.get("sys") or ""
    local_root = profile["local_root"]
    sdc = req.get("sdc") or ""
    if capability == "synth" and not sdc:
        return _result(capability, "error", "综合没有 SDC", profile)
    if capability == "synth" and _sdc_has_clock(_resolve(local_root, sdc)) is False:
        return _result(capability, "error", "综合用的 SDC 没有 create_clock", profile)
    netlist = req.get("netlist") or _synth_netlist(sys_name)
    if capability == "sta" and not netlist:
        return _result(capability, "error", "时序没有网表", profile)
    # 只有 sta 才去找“上一次综合生成的 SDC”；把它挂到 coverage/lint 的运行记录上，
    # 会让那份记录随后被判定“输入已变更”，把本来有效的运行挡在闸门外。
    sdc_used = ""
    if capability == "sta":
        sdc_used = sdc or _synth_sdc(sys_name)
        if not sdc_used:
            return _result(capability, "error", "时序没有 SDC", profile)
    builders = {
        "lint": lambda: drv.lint_script(profile, sys_name, req.get("rtl") or ("%s/rtl" % sys_name)),
        "coverage": lambda: drv.coverage_script(
            profile, sys_name, req.get("module") or "", req.get("scenario") or "sys"),
        "synth": lambda: drv.synth_script(
            profile, sys_name, req.get("lib") or "default",
            req.get("top") or "", req.get("rtl_dir") or "", _mirror_path(profile, sdc)),
        "sta": lambda: drv.sta_script(
            profile, sys_name, req.get("corner") or "typical",
            _mirror_path(profile, netlist), _mirror_path(profile, sdc_used)),
    }
    if capability not in builders:
        return _result(capability, "error", "未知能力 %s" % capability, profile)
    script = builders[capability]()
    scenario = req.get("scenario") or "sys"
    module_name = req.get("module") or ""
    scope = {
        "scenario": scenario,
        "module": module_name,
        "rtl": req.get("rtl") or "",
        "rtl_dir": req.get("rtl_dir") or "",
        "sdc": sdc,
        "netlist": netlist,
        "top": req.get("top") or "",
        "corner": req.get("corner") or "typical",
        # coverage 的最终准出标志（方案 §9.3）：只有 final 收集参与签核对账。
        "final": bool(req.get("final")),
        "iteration": str(req.get("iteration") or ""),
    }
    if capability == "lint":
        # 行 7 按模块查记录，先定下这次 lint 覆盖了哪些模块。
        scope["modules"] = _lint_modules(local_root, sys_name, scope["rtl"])
    transport, error = _open_transport(profile, drv, sys_name, capability, scenario,
                                       module_name, scope)
    if error:
        return _result(capability, "error", error, profile)
    if req.get("dry_run"):
        return _result(capability, "dry_run", transport.preview(script), profile,
                       {"dry_run": True})
    # SDC 是输入不是产物，路径清单在运行前就能定死；前后摘要按同一组路径算。
    sdc_paths = []
    if capability in ("synth", "sta"):
        for candidate in (sdc, sdc_used):
            path = _resolve(local_root, candidate)
            if path and os.path.isfile(path) and path not in sdc_paths:
                sdc_paths.append(path)
    # 同步之前先算输入摘要与（lint 的）逐模块摘要，拉回后由 record_run 再算一次比对。
    pre = _pre_run_digest(capability, sys_name, scenario, module_name,
                          extra_paths=sdc_paths, netlist=netlist)
    pre_modules = {}
    if capability == "lint":
        pre_modules = _pre_lint_module_digests(
            local_root, sys_name, req.get("rtl") or ("%s/rtl" % sys_name))
    started = time.monotonic()
    log, _returncode, products, lock, error = transport.run(script, req.get("wall") or 3600)
    elapsed = round(time.monotonic() - started, 3)
    if error:
        return _result(capability, "error", error, profile)
    folder = FOLDER.get(capability, "work")
    log_rel = _write_log(os.path.join(sys_name, folder) if sys_name else "", capability, log)
    checks = drv.parse(capability, log, "")
    # driver 的实测工具版本 + 剖面 UVM 版本进入冻结五元组。
    _record_tool_versions(profile, checks)
    if capability == "synth" and hasattr(drv, "synth_products"):
        # 本次综合写出的网表与 SDC 文件名：run sta 按名字取，不按字母序猜。
        checks.update(drv.synth_products(sys_name, req.get("top") or ""))
    sys_root = os.path.join(local_root, sys_name) if sys_name else ""
    status = judge(capability, checks, profile, sys_root=sys_root,
                   state=_load_state(sys_name), scope=scope)
    artifacts = sorted(set(products) | set(log_rel))
    notes = []
    if checks.get("cov_unwaived"):
        notes.append("cov_gate.txt 下调了阈值但没有豁免：" + "；".join(checks["cov_unwaived"]))
    version_note = _version_note(profile, capability, checks)
    if version_note:
        notes.append(version_note)
    result = _result(capability, status, _conclusion(capability, status), profile,
                     checks, artifacts, scope, sdc_paths)
    result["lock"] = lock
    result["inputs_digest_pre"] = pre
    result["elapsed_s"] = elapsed
    if capability == "lint":
        result["module_digests_pre"] = pre_modules
    if notes:
        result["note"] = "；".join(notes)
    return result


def _resolve(local_root, path):
    if not path:
        return ""
    return path if os.path.isabs(path) else os.path.join(local_root, path)


def _lint_modules(local_root, sys_name, rtl):
    """这次 lint 到底覆盖了哪些模块（行 7 按模块查记录）。"""
    target = rtl or ("%s/rtl" % sys_name)
    path = _resolve(local_root, target)
    modules = []
    if os.path.isfile(path):
        modules.append(os.path.basename(path).rsplit(".", 1)[0])
    elif os.path.isdir(path):
        for fn in sorted(os.listdir(path)):
            if fn.endswith((".v", ".sv")):
                modules.append(fn.rsplit(".", 1)[0])
    return modules


def _latest_synth_run(sys_name):
    if not sys_name:
        return None
    try:
        from framework.state import load_state
        state = load_state(project_root(), sys_name)
    except FileNotFoundError as exc:
        del exc
        return None
    for run in reversed(state.get("runs") or []):
        if run.get("capability") == "synth":
            return run
    return None


def _synth_product(sys_name, key, suffix):
    """按上一轮综合记下的文件名取网表 / SDC。

    不带 --netlist 时原是在最近一次综合的全部产物里按字母序取第一个 `.v`，
    `dc/` 里有别的顶层留下的网表时就会取错。综合驱动在 checks 里报了本次
    写出的文件名，这里按名字取；老记录没有名字时退回按后缀取。
    """
    run = _latest_synth_run(sys_name)
    name = ((run or {}).get("checks") or {}).get(key) or ""
    if name:
        for art in run.get("artifacts") or []:
            text = str(art)
            if text == name or text.endswith("/" + name):
                return text
    return _artifact_ending(sys_name, suffix)


def _synth_netlist(sys_name):
    return _synth_product(sys_name, "netlist", ".v")


def _synth_sdc(sys_name):
    return _synth_product(sys_name, "sdc", ".sdc")


def _artifact_ending(sys_name, suffix):
    if not sys_name:
        return ""
    try:
        from framework.state import load_state
        state = load_state(project_root(), sys_name)
    except FileNotFoundError as exc:
        del exc
        return ""
    for run in reversed(state.get("runs") or []):
        if run.get("capability") != "synth":
            continue
        for art in run.get("artifacts") or []:
            if str(art).endswith(suffix):
                return art
    return ""


def _write_log(rel_dir, stem, log):
    """把整段输出写到 <rel_dir>/<stem>.log，返回相对路径列表。

    先写同目录临时文件再原子替换：日志落盘在工作目录锁之外，同一
    (sys, scenario, module) 的并行派工可能写同一个路径，读到的要么是完整的
    一份、要么是另一份，不会是两份交错的半截。
    """
    if not rel_dir:
        return []
    rel = os.path.join(rel_dir, stem + ".log")
    path = os.path.join(project_root(), rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handle, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=stem + ".",
                                  suffix=".tmp")
    replaced = False
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            fh.write(log)
        os.replace(tmp, path)
        replaced = True
    finally:
        # 写一半崩掉时清掉 .tmp 残留；替换成功后 tmp 已不存在，不用再动。
        if not replaced:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
    return [rel.replace(os.sep, "/")]


def _result(capability, status, summary, profile, checks=None, artifacts=None,
            scope=None, sdc_paths=None):
    return {
        "capability": capability,
        "status": status,
        "summary": summary,
        "checks": checks or {},
        "artifacts": artifacts or [],
        "scope": scope or {},
        "sdc_paths": list(sdc_paths or []),
        "profile_id": profile.get("id", ""),
    }


# ---- 长任务作业（run --detach）----------------------------------------------
# 作业文件落在 `<sys>/work/jobs/<job_id>.json`：父进程写请求与初始状态后立即返回，
# 后台子进程（`--_execute-job <作业文件>`）跑完整个运行流程再回写状态与结果摘要。
# 状态只有四种：pending（已排）、running（后台进程已启动并持工作目录锁）、
# done（运行流程跑完且结论是 pass/dry_run/unavailable）、failed（运行结论 fail/error，
# 或后台进程自己异常退出）；失败与超时都靠这份文件留痕。
JOB_STATUSES = ("pending", "running", "done", "failed")
JOB_TERMINAL = ("done", "failed")


def job_now():
    """作业时间戳：与 state 记录同格式（秒级），便于并排阅读。"""
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def jobs_dir(root, sys_name):
    return os.path.join(root, sys_name, "work", "jobs")


def job_path(root, sys_name, job_id):
    return os.path.join(jobs_dir(root, sys_name), job_id + ".json")


def new_job_id(capability):
    """作业号：能力 + 时间 + 随机后缀；同一秒内并发 detach 也不重名。"""
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    return "%s-%s-%s" % (capability, stamp, os.urandom(2).hex())


def job_output_path(path):
    """后台进程的 stdout/stderr 落点；后缀 `.out` 不在 KEEP_SUFFIX 里，
    不会被 `_local_products` 当成运行产物收进运行记录。"""
    stem = path[:-len(".json")] if path.endswith(".json") else path
    return stem + ".out"


def job_alive(job):
    """running 作业的后台进程是否还在：只对 status=running 且 pid>0 的作业探活；
    pid 字段缺失/脏值按存活处理（不误标）。os.kill(pid, 0) 只探活、不发信号。"""
    if (job or {}).get("status") != "running":
        return True
    try:
        pid = int(job.get("pid") or 0)
    except (TypeError, ValueError):
        return True
    if pid <= 0:
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # 进程存在但属别的用户：按存活处理
    return True


def reap_dead_job(path, job):
    """读作业时收尸（审查项：作业卡死恢复）：status=running 且 pid>0，但 pid 对应
    的进程已不存在（机器重启、后台进程被杀都不会回写作业文件）→ 标 failed 并
    注明可重跑。走 write_job 的原子替换写路径（作业文件没有跨进程锁，原子替换
    就是它的并发约定），`run wait` 因此能见到终态、不再无限等。"""
    if job_alive(job):
        return job
    dead = dict(job)
    dead["status"] = "failed"
    dead["finished_at"] = job_now()
    note = "进程已不存在（疑似中断），可重跑"
    dead["error"] = ("%s；%s" % (dead.get("error"), note)) if dead.get("error") else note
    return write_job(path, dead)


def read_job(path):
    with open(path, encoding="utf-8") as fh:
        job = json.load(fh)
    if isinstance(job, dict):
        # list/read 作业都经这里：死作业在读取路径上显形。
        job = reap_dead_job(path, job)
    return job


def write_job(path, job):
    """原子写作业文件：读的一方要么看到上一版、要么看到完整的新一版。"""
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    tmp = path + ".tmp"
    replaced = False
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(job, fh, ensure_ascii=False, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, path)
        replaced = True
    finally:
        # 写一半崩掉时清掉 .tmp 残留；替换成功后 tmp 已不存在，不用再动。
        if not replaced:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
    return job


def update_job(path, **fields):
    """读最新内容再改字段后写回：后台进程启动时补 pid/状态，不会被父进程覆盖。"""
    try:
        job = read_job(path)
    except (OSError, ValueError):
        job = {}
    job.update(fields)
    return write_job(path, job)


def create_job(root, sys_name, capability, req, wall=0):
    """父进程写作业文件并返回 (路径, 作业 dict)。pid 由后台进程启动时补。"""
    job_id = new_job_id(capability)
    path = job_path(root, sys_name, job_id)
    job = {
        "id": job_id,
        "capability": capability,
        "sys": sys_name,
        "request": dict(req),
        "status": "pending",
        "pid": 0,
        "created_at": job_now(),
        "started_at": "",
        "finished_at": "",
        "result": None,
        "record": "",
        "exit_code": None,
        "error": "",
        "job_file": os.path.relpath(path, root).replace(os.sep, "/"),
        "output": os.path.relpath(job_output_path(path), root).replace(os.sep, "/"),
        "wall": int(wall or 0),
    }
    write_job(path, job)
    return path, job


def _job_sys_names(root):
    """仓库里哪些子系统目录下有作业（不带 --sys 时按目录找，不读 state.json）。"""
    try:
        names = sorted(os.listdir(root))
    except OSError as exc:
        del exc
        return []
    return [name for name in names
            if not name.startswith(".")
            and os.path.isdir(os.path.join(root, name, "work", "jobs"))]


def find_job(root, job_id, sys_name=""):
    """按作业号找工作文件；不给 sys 时扫所有带 jobs 目录的子系统。"""
    if sys_name:
        path = job_path(root, sys_name, job_id)
        return path if os.path.isfile(path) else ""
    for name in _job_sys_names(root):
        path = job_path(root, name, job_id)
        if os.path.isfile(path):
            return path
    return ""


def list_jobs(root, sys_name=""):
    """作业摘要（新→旧）：id、能力、状态、开始时间、结论。"""
    names = [sys_name] if sys_name else _job_sys_names(root)
    jobs = []
    for name in names:
        folder = jobs_dir(root, name)
        try:
            items = sorted(os.listdir(folder))
        except OSError as exc:
            del exc
            continue
        for fn in items:
            if not fn.endswith(".json"):
                continue
            try:
                jobs.append(read_job(os.path.join(folder, fn)))
            except (OSError, ValueError):
                continue
    return sorted(jobs, key=lambda item: (item.get("created_at") or "",
                                          item.get("id") or ""), reverse=True)

