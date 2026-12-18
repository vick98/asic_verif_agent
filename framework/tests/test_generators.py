# 作者：vick
# 邮箱：ykun@yk9811.com

"""tb-gen / case record / replay-gen 的最小验收。"""

import os
import subprocess
import sys
import unittest

from framework.tests.util import RepoTest, doc, make_handoff, write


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
        # 行 4 的独立审查输入：环境架构（端口表 vs 交付包 extracts/ports.json）。
        write(os.path.join(root, "demo", "env_doc", "demo_env_arch.md"), doc("demo 环境架构", [
            ("DUT 顶层与层次", "demo：顶层 demo_dut。"),
            ("环境划分",
             "| agent | env | 职责 |\n|---|---|---|\n| uvm_agent | uvm_env | 激励与监测 |"),
            ("接口与连接",
             "| 名字 | 方向 | 位宽 | 时钟域 | 说明 | 来源 |\n|---|---|---|---|---|---|\n| clk | input | 1 | clk | 时钟 | A001 |"),
            ("配置与寄存器", "配置经 RAL 下发。"),
            ("通过准则", "scb 比对 + sva。"),
            ("时钟复位与超时", "复位 10 cycle；超时 1ms。"),
            ("覆盖率目标", "line/cond/fsm/tgl/func 见 cov_plan。"),
            ("回归与签核准则", "全量回归 pass。"),
        ]))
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
