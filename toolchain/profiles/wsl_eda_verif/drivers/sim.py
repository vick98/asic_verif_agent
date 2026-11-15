# 作者：vick
# 邮箱：ykun@yk9811.com

"""UVM 验证框架的 VCS 仿真驱动（UVM 1.2 公共子集）。

drivers 由 framework/profile_run.py 经 importlib 动态加载成独立模块：本文件只依赖
标准库与 yaml，不 import 框架；需要与框架同口径的常量（输入白名单、排除表、dut
判定）以本地副本维护，来源在各自注释里注明。
"""

import os
import re
import shlex

import yaml

EXCLUDES = ("simv", "simv.daidir", "csrc", "*.vdb", "*.fsdb", "*.vcd", "ucli.key",
            "*.daidir", "*.so", "*.o", "*.a", "*.key", "*.log.bak")

# ---- 输入白名单（风格与口径参照 framework/profile_run.py 的 DEFINE_RE）-----------
# --tc/--seed/--seeds/--timeout-us/--module 与交付包名会原样拼进远端
# `ssh <alias> bash -s` 的脚本文本，放开字符就是远端注入口（审查项 H5），
# 所以插值前一律过白名单；仍要进 shell 的再统一补 shlex.quote 兜底。
TC_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
SEED_RE = re.compile(r"^-?\d+$")
COUNT_RE = re.compile(r"^\d+$")
MODULE_RE = re.compile(r"^[A-Za-z0-9_]+$")
PKG_SEG_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def _checked(value, pattern, what):
    """白名单校验：不匹配就拒绝（ValueError 由运行层翻成 error 运行记录，不崩栈）。"""
    text = str(value or "").strip()
    if not text or not pattern.match(text):
        raise ValueError("%s 只接受 %s 形式：%r" % (what, pattern.pattern, text))
    return text


def _local_root(profile):
    return (profile.get("local_root") or "").rstrip("/")


def dut_of(profile, sys_name, module=""):
    if module:
        return module
    base = os.path.join(_local_root(profile), sys_name, "testbench")
    if os.path.isdir(base):
        for name in sorted(os.listdir(base)):
            if os.path.isdir(os.path.join(base, name)) and any(
                    fn.endswith("_tb.f") for fn in os.listdir(os.path.join(base, name))):
                return name
    return sys_name


def workdir(profile, scenario, sys_name, module):
    """远端工作目录：pubip 场景落 pub_code/work/<module>/（与 profile_run 的日志、
    回拉落点及 eda_mcp.workdir 同一口径）；其余场景落 <sys>/work/<dut>/。"""
    mirror = profile["mirror_root"].rstrip("/")
    dut = dut_of(profile, sys_name, module)
    if scenario == "pubip":
        return "%s/pub_code/work/%s" % (mirror, module or dut)
    return "%s/%s/work/%s" % (mirror, sys_name, dut)


def version_line(profile):
    binary = (profile.get("vcs") or {}).get("bin") or "vcs"
    return "echo \"TOOL_VERSION sim $(%s -ID 2>&1 | head -n 1)\"" % binary


def _current_pkg(profile, sys_name):
    """读 input/<sys>_handoff.yaml 的当前包，返回相对 workdir 的包目录（失败返回空）。

    文件在**本地**读（local_root 侧的工作树，rsync 之前），不在远端；解析用
    yaml.safe_load（原来按行找 "package:"，注释行与多行值都会骗过裸文本解析）。
    包值形如 handoff/<pkg-id>（script/framework.py 的导入写盘约定），会拼进远端
    find 命令——逐段过 PKG_SEG_RE 白名单并拒绝 . / .. 段（审查项 H5），不合法返回空。
    """
    path = os.path.join(_local_root(profile), sys_name, "input", "%s_handoff.yaml" % sys_name)
    if not os.path.isfile(path):
        return ""
    try:
        with open(path, encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
    except (OSError, yaml.YAMLError):
        return ""
    if not isinstance(data, dict):
        return ""
    pkg = str(data.get("package") or "").strip().strip("/")
    segments = pkg.split("/") if pkg else []
    if not segments or not all(seg not in (".", "..") and PKG_SEG_RE.match(seg)
                               for seg in segments):
        return ""
    return "../../input/" + pkg


def vcs_line(profile, scenario, sys_name, module, wave="off", coverage=False, defines=()):
    vcs = profile.get("vcs") or {}
    dut = dut_of(profile, sys_name, module)
    pkg = _current_pkg(profile, sys_name)
    common = [str(item) for item in (vcs.get("common") or [])]
    parts = [vcs.get("bin") or "vcs"] + common
    lib_args = (profile.get("uvm") or {}).get("lib_args") or []
    parts.extend(str(item) for item in lib_args)
    if coverage:
        cov = profile.get("coverage") or {}
        parts.extend(str(item) for item in (cov.get("compile_args") or []))
        parts.append("-cm_dir ./cov.vdb")
        parts.append("-cm_hier %s/toolchain/profiles/%s/coverage.cfg"
                     % (profile["mirror_root"].rstrip("/"), profile.get("id") or "wsl_eda_verif"))
    parts += ["-f", "../../testbench/%s/%s_tb.f" % (shlex.quote(dut), shlex.quote(dut)),
              vcs.get("libext", "+libext+.v+.sv")]
    # DUT：pre-RTL 自测用 stub；GLS 用当前包的网表；其余用当前包的 RTL。
    if scenario == "selftest":
        parts.append("+define+TB_DUT_STUB")
    elif scenario == "gls":
        parts.append("+define+GLS")
        # 网表 + 本实例的单元行为模型（工具环境缺晶圆厂 Verilog 模型时用，报告注明）。
        netlist = pkg + "/netlist" if pkg else "../../input/handoff"
        parts.append("$(find %s -maxdepth 1 \\( -name '*.v' -o -name '*.sv' \\) "
                     "| tr '\\n' ' ')" % shlex.quote(netlist))
        parts.append("$(find %s -maxdepth 1 -name '*.v' 2>/dev/null | tr '\\n' ' ')"
                     % shlex.quote("../../testbench/%s/gls" % dut))
    else:
        rtl = pkg + "/rtl" if pkg else "../../input/handoff"
        parts.append("$(find %s -maxdepth 1 \\( -name '*.sv' -o -name '*.v' \\) "
                     "| tr '\\n' ' ')" % shlex.quote(rtl))
    if wave == "fsdb":
        # FSDB 档由编译期 TB_DUMP_FSDB 打开 tb_uvm_common/uvm_tb_define.svh 的
        # $fsdbDumpfile/$fsdbDumpvars 分支，文件名 <TB_DUMP_TAG>_case<N>.fsdb
        # 与 profile_run/dbg 的搜索口径一致。
        parts.append(vcs.get("fsdb_extra", "+nolibcell"))
        parts.append("+define+DEBUG_CODE_EN +define+TB_DUMP_FSDB")
        parts.append(vcs.get("fsdb_debug", "-debug_access+all"))
        tab = vcs.get("fsdb_pli_tab", "")
        pli = vcs.get("fsdb_pli_a", "")
        if tab:
            parts.append("-P %s" % tab)
        if pli:
            parts.append(pli)
        parts.append(vcs.get("fsdb_ldflags", ""))
    elif wave == "vcd":
        # VCD 走 Verilog 标准 $dumpfile/$dumpvars，由 TB_WAVE_EN 打开（driver 侧补
        # define——原来只给 DEBUG_CODE_EN，波形宏根本不亮）；文件名
        # <TB_DUMP_TAG>_case<N>.vcd 与 FSDB 同一命名口径。
        parts.append("+define+DEBUG_CODE_EN +define+TB_WAVE_EN")
    for item in defines or ():
        parts.append("+define+" + str(item))
    parts.append("-l compile.log")
    return " ".join(p for p in parts if p)


def rewrite_line(profile, sys_name, module):
    """把 .f 里烘死的绝对路径替换成镜像根（只做常见根目录替换）。"""
    mirror = profile["mirror_root"].rstrip("/")
    local = _local_root(profile)
    return ("find %s -name '*.f' -not -path '*/.git/*' -not -path '*/work/*' -print0 "
            "| xargs -0 -r sed -i -e 's|%s|%s|g'" % (shlex.quote(mirror), local, mirror))


def _tests(profile, sys_name, dut):
    base = os.path.join(_local_root(profile), sys_name, "testbench", dut, "tc")
    tests = []
    if os.path.isdir(base):
        for fn in sorted(os.listdir(base)):
            if not fn.endswith("_test.sv"):
                continue
            text = ""
            try:
                with open(os.path.join(base, fn), encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
            except OSError:
                continue
            matched = re.search(r"class\s+(\w+_test)\b", text)
            tests.append(matched.group(1) if matched else fn[:-3])
    return tests


def remote_script(profile, scenario, sys_name, module, wave="off", coverage=False,
                  compile_only=False, tc="", seed="", seeds=None, wall=3600,
                  timeout_us="", defines=()):
    # 白名单校验先行（审查项 H5）：这些值下面会原样拼进远端 bash 脚本。
    if tc:
        tc = _checked(tc, TC_RE, "--tc")
    if seed:
        seed = _checked(seed, SEED_RE, "--seed")
    seeds = [_checked(item, SEED_RE, "--seeds") for item in (seeds or []) if item]
    if timeout_us:
        timeout_us = _checked(timeout_us, COUNT_RE, "--timeout-us")
    if module:
        module = _checked(module, MODULE_RE, "--module")
    try:
        wall_seconds = int(wall)
    except (TypeError, ValueError):
        raise ValueError("--wall 只接受整数秒：%r" % (wall,))
    if wall_seconds <= 0:
        raise ValueError("--wall 只接受正整数秒：%r" % (wall,))
    work = workdir(profile, scenario, sys_name, module)
    dut = dut_of(profile, sys_name, module)
    compile_line = vcs_line(profile, scenario, sys_name, module, wave, coverage, defines)
    seed_list = [s for s in (seeds or []) if s] or ([seed] if seed else [""])
    tests = [tc] if tc else _tests(profile, sys_name, dut)
    if not tests:
        tests = [dut + "_tc_all"]
    lines = ["set -u", version_line(profile), rewrite_line(profile, sys_name, module),
             "mkdir -p %s" % shlex.quote(work), "cd %s" % shlex.quote(work),
             "rm -rf cov.vdb simv simv.daidir", compile_line,
             "rc=$?", "if [ \"$rc\" -ne 0 ]; then echo COMPILE_FAIL; exit 2; fi"]
    if not compile_only:
        lines.append("set +e")
        case_id = 0
        for one in seed_list:
            for test in tests:
                case_id += 1
                plus = ["+TC=%s" % shlex.quote(test)]
                if one:
                    plus += ["+SEED=%s" % shlex.quote(one),
                             "+ntb_random_seed=%s" % shlex.quote(one)]
                if timeout_us:
                    plus.append("+TB_TIMEOUT_US=%s" % shlex.quote(timeout_us))
                # 波形文件按 <TB_DUMP_TAG>_case<N> 命名（tb_uvm_common/uvm_tb_define.svh
                # 与 profile_run/dbg 的搜索口径一致）：N 是本次脚本的运行序号，
                # 多 seed/多用例互不覆盖。
                plus.append("+CASE_ID=%d" % case_id)
                if coverage:
                    plus += ["-cm", "line+cond+fsm+tgl",
                             "-cm_name", "%s_seed%s" % (test, one or "0")]
                log_name = "sim_%s_seed%s.log" % (test, one or "0")
                lines.append("timeout %s ./simv %s > %s 2>&1"
                             % (wall_seconds, " ".join(plus), shlex.quote(log_name)))
                lines.append("run_rc=$?")
                lines.append("echo \"TEST_RUN test=%s seed=%s rc=$run_rc\"" % (test, one or "0"))
                lines.append("if [ \"$run_rc\" -eq 124 ]; then echo WALL_TIMEOUT test=%s seed=%s; fi"
                             % (test, one or "0"))
                lines.append("if [ \"$run_rc\" -ne 0 ] && [ \"$run_rc\" -ne 124 ]; then "
                             "echo SEED_CRASH seed=%s test=%s rc=$run_rc; fi"
                             % (one or "0", test))
                lines.append("echo \"SEED_RESULT seed=%s pass=$(grep -c 'RESULT.*PASS' %s || true) "
                             "fail=$(grep -c 'RESULT.*FAIL' %s || true)\""
                             % (one or "0", shlex.quote(log_name), shlex.quote(log_name)))
                lines.append("cat %s" % shlex.quote(log_name))
        lines.append("set -e")
    return "\n".join(lines) + "\n"

def rsync_line(profile):
    host = profile["ssh_alias"]
    local = _local_root(profile) + "/"
    mirror = profile["mirror_root"]
    excludes = " ".join("--exclude %s" % item for item in profile.get("sync_excludes") or [])
    return "rsync -avz --delete %s %s %s:%s/" % (
        excludes, shlex.quote(local), shlex.quote(host), shlex.quote(mirror))


def pull_line(profile, sys_name, capability, scope=None):
    scope = scope or {}
    host = profile["ssh_alias"]
    mirror = profile["mirror_root"].rstrip("/")
    local = _local_root(profile)
    module = scope.get("module") or ""
    dut = dut_of(profile, sys_name, module)
    # pubip 的产物落 pub_code/work/<module>/，与 profile_run._local_products 同口径。
    if (scope.get("scenario") or "sys") == "pubip":
        rel = "pub_code/work/%s" % (module or dut)
    else:
        rel = "%s/work/%s" % (sys_name, dut)
    remote = "%s/%s" % (mirror, rel)
    dest = "%s/%s" % (local, rel)
    excludes = " ".join("--exclude %s" % shlex.quote(item) for item in EXCLUDES)
    return "rsync -avz %s %s:%s/ %s/ || true" % (
        excludes, shlex.quote(host), shlex.quote(remote), shlex.quote(dest + "/"))


def _tool_versions(text):
    return dict(re.findall(r"(?m)^TOOL_VERSION\s+(\S+)[ \t]+(.+?)[ \t]*$", text or ""))


def parse(capability, log_text, artifact_dir=""):
    text = log_text or ""
    checks = {
        "result_pass": len(re.findall(r"RESULT\s*:\s*PASS", text)),
        "result_fail": len(re.findall(r"RESULT\s*:\s*FAIL", text)),
        "compile_error": 1 if "COMPILE_FAIL" in text else 0,
        "wall_timeout": 1 if "WALL_TIMEOUT" in text else 0,
        "seeds_total": 0,
        "seeds_failed": 0,
        "sim_crash": 0,
    }
    versions = _tool_versions(text)
    if versions:
        checks["tool_versions"] = versions
    per_seed = {}
    for matched in re.finditer(r"SEED_RESULT seed=(\S+) pass=(\d+) fail=(\d+)", text):
        seed = matched.group(1)
        item = per_seed.setdefault(seed, {"pass": 0, "fail": 0})
        item["pass"] += int(matched.group(2))
        item["fail"] += int(matched.group(3))
    if per_seed:
        checks["seed_results"] = per_seed
        checks["seeds_total"] = len(per_seed)
        checks["seeds_failed"] = sum(1 for item in per_seed.values() if item["fail"])
    cases_run = len(re.findall(r"\[CASE_END\]", text))
    if cases_run:
        checks["cases_run"] = cases_run
    crashes = re.findall(r"SEED_CRASH seed=(\S+)(?: test=(\S+))? rc=(\d+)", text)
    if crashes:
        checks["sim_crash"] = 1
        checks["crashes"] = ["seed=%s %s rc=%s" % (item[0], item[1], item[2]) for item in crashes]
    if checks["result_fail"]:
        checks["seeds_failed"] = max(checks["seeds_failed"], checks["result_fail"])
    return checks
