# 作者：vick
# 邮箱：ykun@yk9811.com

"""运行时修复回归：远端脚本注入白名单、judge 脏值、死作业收尸、toolchain/active 提示。

覆盖审查项（不真跑 ssh/仿真）：
① --tc/--seed/--seeds/--timeout-us/--module 脏值被 driver 白名单拒绝；合法值生成的
   远端脚本文本逐行核对（+TC/+SEED/+TB_TIMEOUT_US/+CASE_ID、vcd 补 TB_WAVE_EN、
   fsdb 保留 TB_DUMP_FSDB）；
② judge 对 synth/sta 的脏浮点值不崩栈、落 error 判定，干净值口径不变；
③ 作业记录 pid 已不存在时，读取路径把它标 failed 并注明"进程已不存在（疑似中断），
   可重跑"（run wait 因此能见到终态）；活 pid 不误标；
④ toolchain/active 缺失时 active_name 给中文提示"先跑 doctor 或创建该文件"。
另覆盖：LocalTransport 超时杀整组、_current_pkg 的 yaml 解析与包名白名单、
eda.py/sim.py 的 dut_of 与 pull 排除表口径一致、eda_mcp 波形目录两级布局。
"""

import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import unittest

import yaml

from framework.tests import util as test_util
from framework.tests.util import RepoTest, write

_PROFILE = {
    "id": "wsl_eda_verif",
    "ssh_alias": "eda_host",
    "mirror_root": "/srv/mirror",
    "local_root": "/no/such/local",  # 故意不存在：driver 的本地扫描全部落空
}


def _driver(profile_name, filename):
    """把剖面 driver 当独立模块加载（与 profile_run._driver 的加载方式一致）。"""
    spec = importlib.util.spec_from_file_location(
        "fix_runtime_%s_%s" % (profile_name, filename[:-3]),
        os.path.join(test_util.checkout_root(), "toolchain", "profiles",
                     profile_name, "drivers", filename))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _dead_pid():
    """拿一个确定已退出且被收尸的 pid（进程表里查不到，探活必为死）。"""
    for _ in range(50):
        proc = subprocess.Popen([sys.executable, "-c", "pass"])
        proc.wait()  # wait 掉才算收尸，pid 才真正空出来
        try:
            os.kill(proc.pid, 0)
        except ProcessLookupError:
            return proc.pid
    raise AssertionError("拿不到一个已退出的 pid")


class FixRuntimeTest(RepoTest):
    # ---------------------------------------------------------------- ① 注入面
    def test_remote_script_rejects_dirty_inputs(self):
        """--tc/--seed/--seeds/--timeout-us/--module 的脏值一律被白名单拒绝。"""
        drv = _driver("wsl_eda_verif", "sim.py")
        base = dict(scenario="sys", sys_name="demo", module="demo_mod", wave="off")
        cases = [
            ({"tc": "x;rm"}, "--tc"),
            ({"tc": "demo_tc_ok && echo pwned"}, "--tc"),
            ({"seed": "1;2"}, "--seed"),
            ({"seeds": ["1", "a $(x)"]}, "--seeds"),
            ({"timeout_us": "-5"}, "--timeout-us"),
            ({"timeout_us": "100; echo pwned"}, "--timeout-us"),
            ({"module": "../.."}, "--module"),
            ({"module": "m'; rm -rf /; '"}, "--module"),
            ({"wall": "60; echo pwned"}, "--wall"),
        ]
        for patch, what in cases:
            kwargs = dict(base)
            kwargs.update(patch)
            with self.assertRaises(ValueError, msg=patch):
                drv.remote_script(_PROFILE, **kwargs)
            # 拒绝必须发生在任何脚本文本之前——没有"部分生成"的中间产物可拿。

    def test_remote_script_valid_values_and_case_id(self):
        """合法值生成的脚本文本逐行核对：plusargs、CASE_ID 递增、波形 define。"""
        drv = _driver("wsl_eda_verif", "sim.py")
        script = drv.remote_script(
            _PROFILE, "sys", "demo", "demo_mod", "vcd", False, False,
            tc="demo_tc_ok", seed="42", wall=600, timeout_us="5000")
        self.assertIn("+TC=demo_tc_ok", script)
        self.assertIn("+SEED=42", script)
        self.assertIn("+ntb_random_seed=42", script)
        self.assertIn("+TB_TIMEOUT_US=5000", script)
        # 波形链路：case 号来自 driver 的运行序号，多 seed/多用例互不覆盖。
        self.assertIn("+CASE_ID=1", script)
        self.assertIn("+define+DEBUG_CODE_EN +define+TB_WAVE_EN", script)
        self.assertIn("timeout 600 ./simv +TC=demo_tc_ok +SEED=42 +ntb_random_seed=42 "
                      "+TB_TIMEOUT_US=5000 +CASE_ID=1 > sim_demo_tc_ok_seed42.log 2>&1",
                      script)
        multi = drv.remote_script(_PROFILE, "sys", "demo", "demo_mod", "off",
                                  False, False, tc="demo_tc_ok", seeds=["1", "2"])
        self.assertIn("+CASE_ID=1", multi)
        self.assertIn("+CASE_ID=2", multi)
        fsdb = drv.remote_script(_PROFILE, "sys", "demo", "demo_mod", "fsdb")
        self.assertIn("+define+DEBUG_CODE_EN +define+TB_DUMP_FSDB", fsdb)
        # 安全路径不引入多余引号；工作目录仍在 <sys>/work/<dut>/。
        self.assertIn("mkdir -p /srv/mirror/demo/work/demo_mod", script)
        self.assertIn("cd /srv/mirror/demo/work/demo_mod", script)

    def test_current_pkg_yaml_and_whitelist(self):
        """_current_pkg 改 yaml.safe_load；包值逐段过白名单（拒注入与 .. 穿越）。"""
        drv = _driver("wsl_eda_verif", "sim.py")
        with tempfile.TemporaryDirectory(prefix="fix-runtime-pkg-") as tmp:
            profile = {"mirror_root": "/srv/mirror", "local_root": tmp}
            spec = os.path.join(tmp, "demo", "input", "demo_handoff.yaml")
            write(spec, yaml.safe_dump({"package": "handoff/H-demo-20260101-01"}))
            self.assertEqual(drv._current_pkg(profile, "demo"),
                             "../../input/handoff/H-demo-20260101-01")
            dirty = [
                "package: \"x'; rm -rf /; '\"\n",      # shell 注入
                "package: handoff/../..\n",            # 相对路径穿越
                "package: \"\"\n",                     # 空包名
                "package: handoff/with space\n",       # 空白
                "- a\n- b\n",                          # 非映射（list）
            ]
            for text in dirty:
                write(spec, text)
                self.assertEqual(drv._current_pkg(profile, "demo"), "", text)

    # ---------------------------------------------------------------- ② judge
    def test_judge_dirty_numbers_fail_closed(self):
        """synth/sta 的脏浮点值落 error 判定，不崩栈；干净值口径不变。"""
        from framework.profile_run import judge
        dirty_synth = {"errors": 0, "latches": 0, "setup_wns": "N/A",
                       "setup_violations": 0, "area": 0}
        self.assertEqual(judge("synth", dirty_synth), "error")
        dirty_synth["setup_wns"] = None
        self.assertEqual(judge("synth", dirty_synth), "error")
        self.assertEqual(judge("sta", {"corners": [
            {"setup_wns": "dirty", "hold_wns": 0.1,
             "setup_violations": 0, "hold_violations": 0}]}), "error")
        self.assertEqual(judge("sta", {"corners": [
            {"setup_wns": 0.2, "hold_wns": 0.1,
             "setup_violations": 0, "hold_violations": 0}]}), "pass")
        self.assertEqual(judge("synth", {"errors": 0, "latches": 0, "setup_wns": 0.5,
                                         "setup_violations": 0, "area": 0}), "pass")
        self.assertEqual(judge("sim", {"result_pass": 1}), "pass")

    # ------------------------------------------------------- ③ 死作业收尸
    def test_dead_job_marked_failed_on_read(self):
        """running 作业的 pid 已不存在 → 读取路径把它标 failed 并注明可重跑。"""
        from framework.profile_run import create_job, list_jobs, read_job, update_job
        root = self.copy()
        path, job = create_job(root, "demo", "sim", {"tc": "demo_tc_ok"})
        update_job(path, status="running", pid=_dead_pid())
        reread = read_job(path)
        self.assertEqual(reread["status"], "failed")
        self.assertIn("进程已不存在（疑似中断），可重跑", reread["error"])
        listed = {item["id"]: item for item in list_jobs(root, "demo")}
        self.assertEqual(listed[job["id"]]["status"], "failed")
        # 活 pid 不误标；pending/terminal 状态不探活。
        path2, _job2 = create_job(root, "demo", "sim", {"tc": "demo_tc_ok"})
        update_job(path2, status="running", pid=os.getpid())
        self.assertEqual(read_job(path2)["status"], "running")
        path3, _job3 = create_job(root, "demo", "sim", {})
        self.assertEqual(read_job(path3)["status"], "pending")
    # --------------------------------------------- ④ toolchain/active 提示
    def test_active_missing_message(self):
        """toolchain/active 缺失给中文提示：先跑 doctor 或创建该文件。"""
        root = self.copy()
        os.remove(os.path.join(root, "toolchain", "active"))
        from framework.profile_run import active_name
        with self.assertRaises(FileNotFoundError) as ctx:
            active_name()
        message = str(ctx.exception)
        self.assertIn("toolchain/active", message)
        self.assertIn("doctor", message)

    # --------------------------------------------------- 运行层与波形链路
    def test_run_sim_rejects_dirty_tc_as_error_result(self):
        """run 层把 driver 的白名单拒绝翻成 error 运行记录，不崩栈。"""
        root = self.copy()
        write(os.path.join(root, "toolchain", "active"), "wsl_eda_verif\n")
        from framework.profile_run import run_sim
        result = run_sim({"scenario": "sys", "sys": "demo", "module": "demo_mod",
                          "tc": "x;rm", "seed": "1"})
        self.assertEqual(result["status"], "error")
        self.assertIn("--tc", result["summary"])

    def test_run_sim_dry_run_script_carries_case_id_and_wave_define(self):
        """dry-run 不碰 ssh/仿真，但生成的脚本文本已带 CASE_ID 与波形 define。"""
        root = self.copy()
        write(os.path.join(root, "toolchain", "active"), "wsl_eda_verif\n")
        from framework.profile_run import run_sim
        result = run_sim({"scenario": "sys", "sys": "demo", "module": "demo_mod",
                          "tc": "demo_tc_ok", "seed": "1", "wave": "vcd",
                          "dry_run": True})
        self.assertEqual(result["status"], "dry_run")
        self.assertIn("+TC=demo_tc_ok", result["summary"])
        self.assertIn("+CASE_ID=1", result["summary"])
        self.assertIn("+define+DEBUG_CODE_EN +define+TB_WAVE_EN", result["summary"])

    def test_local_transport_wall_timeout_kills_group(self):
        """LocalTransport 超时 killpg 收整组：立即回 124，脚本里拉起的孙进程随组结束。"""
        from framework.profile_run import LocalTransport
        with tempfile.TemporaryDirectory(prefix="fix-runtime-local-") as tmp:
            transport = LocalTransport({"local_root": tmp}, None)
            start = time.monotonic()
            log, code = transport.execute("sleep 30 & sleep 30\n", wall=1)
            elapsed = time.monotonic() - start
        self.assertEqual(code, 124)
        self.assertIn("WALL_TIMEOUT", log)
        self.assertLess(elapsed, 15, "超时后应在秒级返回（killpg 收整组），不是等满 30s")

    def test_wave_dirs_cover_both_layouts(self):
        """波形目录两级布局：<sys>/work/<dut>/（driver 新布局）与 <sys>/work/（旧布局）。"""
        from framework import eda_mcp
        drv_sim = _driver("wsl_eda_verif", "sim.py")
        with tempfile.TemporaryDirectory(prefix="fix-runtime-wave-") as tmp:
            write(os.path.join(tmp, "demo", "testbench", "bbb", "bbb_tb.f"), "")
            profile = {"mirror_root": "/srv/mirror", "local_root": tmp}
            self.assertEqual(eda_mcp.workdir(profile, "sys", "demo", ""),
                             "/srv/mirror/demo/work/bbb")
            self.assertEqual(
                eda_mcp.wave_dirs(profile, "sys", "demo", ""),
                ["/srv/mirror/demo/work/bbb", "/srv/mirror/demo/work"])
            self.assertEqual(eda_mcp.fsdb_remote_path(profile, "sys", "demo", "", 2),
                             "/srv/mirror/demo/work/bbb/wave_case2.fsdb")
            # 判不出平台目录时退回旧布局；module/pubip 目录唯一。
            bare = {"mirror_root": "/srv/mirror", "local_root": tmp}
            self.assertEqual(eda_mcp.workdir(bare, "sys", "other", ""),
                             "/srv/mirror/other/work")
            self.assertEqual(eda_mcp.wave_dirs(bare, "sys", "other", ""),
                             ["/srv/mirror/other/work"])
            self.assertEqual(eda_mcp.wave_dirs(profile, "pubip", "", "m"),
                             ["/srv/mirror/pub_code/work/m"])

    def test_eda_driver_matches_sim_driver_conventions(self):
        """eda.py 与 sim.py 的 dut_of/workdir 口径一致；pull 带同一张排除表。"""
        drv_sim = _driver("wsl_eda_verif", "sim.py")
        drv_eda = _driver("wsl_eda_verif", "eda.py")
        with tempfile.TemporaryDirectory(prefix="fix-runtime-eda-") as tmp:
            write(os.path.join(tmp, "demo", "testbench", "aaa", "keep.sv"), "")
            write(os.path.join(tmp, "demo", "testbench", "bbb", "bbb_tb.f"), "")
            profile = {"id": "wsl_eda_verif", "ssh_alias": "eda_host",
                       "mirror_root": "/srv/mirror", "local_root": tmp}
            self.assertEqual(drv_sim.dut_of(profile, "demo"), "bbb")
            self.assertEqual(drv_eda.dut_of(profile, "demo"), "bbb")  # 不再看 _tb.f 就取第一个
            self.assertEqual(drv_sim.workdir(profile, "sys", "demo", ""),
                             drv_eda.workdir(profile, "sys", "demo", ""))
            self.assertEqual(drv_sim.workdir(profile, "pubip", "", "pubip_counter"),
                             drv_eda.workdir(profile, "pubip", "", "pubip_counter"))
            pull = drv_eda.pull_line(profile, "demo", "coverage")
            for item in ("simv.daidir", "csrc", "'*.fsdb'", "'*.vcd'", "'*.vdb'"):
                self.assertIn(item, pull, item)
            self.assertIn("/demo/work/bbb/", pull)
            pubip = drv_sim.pull_line(profile, "", "sim",
                                      {"scenario": "pubip", "module": "pubip_counter"})
            self.assertEqual(pubip.count("/pub_code/work/pubip_counter/"), 2, pubip)

    def test_coverage_driver_collects_bin_hits(self):
        """coverage 日志协议把三类仓逐 bin 命中聚成 checks.bin_hits。"""
        drv = _driver("wsl_eda_verif", "eda.py")
        script = drv.coverage_script(_PROFILE, "demo")
        self.assertIn("COV_BIN", script)
        log = "\n".join([
            "100.0 90.0 80.0 70.0 60.0 50.0",
            "COV_BIN COV-F-001 cg_demo.cp_mode 2",
            "COV_BIN COV-P-001 cg_demo.cp_width 3",
            "COV_BIN COV-F-001 cg_demo.cp_mode 4",
            "COV_BIN COV-X-001 cg_demo.cx_mode_width 0",
        ])
        checks = drv.parse("coverage", log)
        self.assertEqual(checks["bin_hits"], {
            "cg_demo.cp_mode": 6,
            "cg_demo.cp_width": 3,
            "cg_demo.cx_mode_width": 0,
        })
        self.assertEqual(checks["bin_owners"]["cg_demo.cx_mode_width"], "COV-X-001")


if __name__ == "__main__":
    unittest.main()
