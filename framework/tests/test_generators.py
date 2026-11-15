# 作者：vick
# 邮箱：ykun@yk9811.com

"""tb-gen / case record / replay-gen 的最小验收。"""

import os
import subprocess
import sys
import unittest

from framework.tests.util import RepoTest, make_handoff


def run(root, *args):
    return subprocess.run([sys.executable, "script/framework.py", *args],
                          cwd=root, env=dict(os.environ, ADF_ROOT=root),
                          capture_output=True, text=True)


class GeneratorTest(RepoTest):
    def test_tb_gen_creates_uvm_skeleton(self):
        root = self.copy()
        from framework.state import init_sys
        init_sys(root, "demo")
        make_handoff(root, "demo")
        proc = run(root, "tb-gen", "demo", "--dut", "demo_dut")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        base = os.path.join(root, "demo", "testbench", "demo_dut")
        for rel in ("demo_dut_if.sv", "demo_dut_tb_pkg.sv", "demo_dut_tb_sim_top.sv",
                    "demo_dut_tb.f", "tc/demo_dut_tc_list.svh", "tc/demo_dut_tc_base.sv",
                    "comp/demo_dut_driver.svh", "comp/demo_dut_refm.svh"):
            self.assertTrue(os.path.isfile(os.path.join(base, rel)), rel)
        self.assertTrue(os.path.isfile(os.path.join(root, "demo", "debug_doc",
                                                    "demo_tb_debug_map.md")))
        proc = run(root, "gate", "demo", "--stop", "4")
        self.assertIn("闸门通过", proc.stdout)

    def test_case_record_and_replay(self):
        root = self.copy()
        from framework.state import init_sys
        init_sys(root, "demo")
        make_handoff(root, "demo")
        proc = run(root, "case", "demo", "record", "--case-id", "CASE-DEMO-001-s1",
                   "--test", "demo_tc_tp1_test", "--seed", "1", "--config", "WIDTH=8",
                   "--first-error", "scb mismatch")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(os.path.isfile(os.path.join(root, "demo", "cases",
                                                    "CASE-DEMO-001-s1.json")))
        proc = run(root, "case", "demo", "replay", "--case-id", "CASE-DEMO-001-s1",
                   "--dut", "demo_dut")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(os.path.isfile(os.path.join(root, "demo", "cases",
                                                    "CASE-DEMO-001-s1_repro.sv")))
