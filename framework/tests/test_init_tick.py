# 作者：vick
# 邮箱：ykun@yk9811.com

"""init/status/tick 骨架。"""

import os
import subprocess
import sys
import unittest

from framework.tests.util import RepoTest


class InitTickTest(RepoTest):
    def test_init_creates_dirs_and_state(self):
        root = self.copy()
        from framework.state import init_sys, state_read
        init_sys(root, "demo")
        for folder in ("input", "vplan_doc", "env_doc", "debug_doc", "testbench",
                       "evidence", "signoff"):
            self.assertTrue(os.path.isdir(os.path.join(root, "demo", folder)), folder)
        state = state_read(root, "demo")
        self.assertEqual(state["stops"][0]["state"], "未开始")

    def test_tick_starts_first_stop(self):
        root = self.copy()
        from framework.state import init_sys, state_read
        from framework.engine import tick_report
        init_sys(root, "demo")
        report = tick_report(root, "demo")
        self.assertIn("自动启动停点 1", report)
        state = state_read(root, "demo")
        self.assertEqual(state["stops"][0]["state"], "进行中")

    def test_gate_on_empty_fails(self):
        root = self.copy()
        from framework.state import init_sys
        init_sys(root, "demo")
        proc = subprocess.run(
            [sys.executable, "script/framework.py", "gate", "demo", "--stop", "1"],
            cwd=root, env=dict(os.environ, ADF_ROOT=root),
            capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("HD0", proc.stdout + proc.stderr)

    def test_status_shows_stop_name(self):
        root = self.copy()
        from framework.state import init_sys
        from framework.engine import status_report
        init_sys(root, "demo")
        text = status_report(root, "demo")
        self.assertIn("验证输入包验收与输入追溯", text)
        self.assertIn("rules/host/plan.md", text)
