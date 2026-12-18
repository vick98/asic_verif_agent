# 作者：vick
# 邮箱：ykun@yk9811.com

"""覆盖率合并/报告驱动（VCS urg）。lint/synth/sta 在验证剖面不启用。

drivers 由 framework/profile_run.py 经 importlib 动态加载成独立模块：不 import 框架，
与 drivers/sim.py 同口径的常量（dut 判定、排除表）以本地副本维护，两边改动要同步。
"""

import os
import re
import shlex

# 与 drivers/sim.py 同一张排除表（审查项：pull 无排除表会把 simv/编译中间件/
# 波形/覆盖率库一并拖回本地）。drivers 是独立动态加载模块，不做跨文件 import。
EXCLUDES = ("simv", "simv.daidir", "csrc", "*.vdb", "*.fsdb", "*.vcd", "ucli.key",
            "*.daidir", "*.so", "*.o", "*.a", "*.key", "*.log.bak")


def _local_root(profile):
    return (profile.get("local_root") or "").rstrip("/")


def dut_of(profile, sys_name, module=""):
    """与 drivers/sim.py 的 dut_of 同一口径（两边改动要同步）：module 给定用 module；
    否则取 testbench 下带 *_tb.f 的平台目录（原来是不看 _tb.f 取第一个目录，
    会跟 sim 跑的 work/<dut>/ 对不上）；再退 sys 名。"""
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
    """远端工作目录，与 drivers/sim.py 的 workdir 同一口径（pubip 落 pub_code）。"""
    mirror = profile["mirror_root"].rstrip("/")
    dut = dut_of(profile, sys_name, module)
    if scenario == "pubip":
        return "%s/pub_code/work/%s" % (mirror, module or dut)
    return "%s/%s/work/%s" % (mirror, sys_name, dut)


def coverage_script(profile, sys_name, module="", scenario="sys"):
    work = workdir(profile, scenario, sys_name, module)
    cov = profile.get("coverage") or {}
    merge = cov.get("merge_cmd") or "urg -dir {vdb_list} -dbname {out}"
    report = cov.get("report_cmd") or "urg -dir {vdb} -report {out} -format text"
    lines = [
        "set -u",
        "cd %s" % shlex.quote(work),
        "VDBS=$(find . -maxdepth 3 -type d -name '*.vdb' | tr '\\n' ' ')",
        "if [ -z \"$VDBS\" ]; then echo NO_VDB; exit 3; fi",
        merge.format(vdb_list="$VDBS", out="merged.vdb"),
        report.format(vdb="merged.vdb", out="cov_report"),
        "if [ -f cov_report/dashboard.txt ]; then",
        "  cat cov_report/dashboard.txt",
        "fi",
        # TB 在 report_phase 输出 COV_BIN <COV-ID> <bin> <hits>。把这些行带进
        # coverage 日志，parse 聚合成 checks.bin_hits 供三类仓逐 bin 准出。
        "find . -maxdepth 3 -type f -name 'sim_*.log' "
        "-exec grep -h '^COV_BIN[[:space:]]' {} + 2>/dev/null || true",
        "echo COV_DONE",
    ]
    return "\n".join(lines) + "\n"


def _cell(text):
    """URG 单元格：数值→float；"--"→"na"；其余（脏值/测试名等）→None。"""
    text = (text or "").strip()
    if text == "--":
        return "na"
    try:
        return float(text)
    except ValueError:
        return None


def parse(capability, log_text, artifact_dir=""):
    """URG dashboard 总计行：SCORE LINE COND TOGGLE FSM [FUNC]，首行为准。

    功能覆盖 func 只收 URG 实测：.vdb 带 covergroup 数据时 dashboard 才有
    FUNC 列。解析不到就不写 func 键——judge 按缺 func 判 error，逼真实
    数据或逐 bin 归因 + 豁免 D 号；不得硬编码 100.0 造数（签核证据）。
    """
    text = log_text or ""
    checks = {}
    for line in text.splitlines():
        cells = line.split()
        if len(cells) < 5 or not re.match(r"^[0-9.]+$", cells[0]):
            continue
        values = [_cell(cells[i]) for i in (1, 2, 3, 4)]
        if any(value is None for value in values):
            continue  # cells[1:5] 有脏值：不是覆盖率行，跳过不猜
        checks["line"], checks["cond"], checks["tgl"], checks["fsm"] = values
        if len(cells) >= 6:
            func = _cell(cells[5])
            if func is not None:
                checks["func"] = func
        break
    bin_hits = {}
    bin_owners = {}
    for matched in re.finditer(
            r"(?m)^COV_BIN[ \t]+(\S+)[ \t]+(\S+)[ \t]+(\d+)[ \t]*$", text):
        cov_id, bin_name, hits = matched.groups()
        bin_hits[bin_name] = bin_hits.get(bin_name, 0) + int(hits)
        bin_owners[bin_name] = cov_id
    if bin_hits:
        checks["bin_hits"] = bin_hits
        checks["bin_owners"] = bin_owners
    return checks


def lint_script(*args, **kwargs):
    raise RuntimeError("验证剖面未提供 lint")


def synth_script(*args, **kwargs):
    raise RuntimeError("验证剖面未提供 synth")


def sta_script(*args, **kwargs):
    raise RuntimeError("验证剖面未提供 sta")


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


def waves(profile, wave):
    return []
