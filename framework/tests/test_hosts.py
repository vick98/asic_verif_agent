# 作者：vick
# 邮箱：ykun@yk9811.com

"""hosts 生成物：AGENTS.md / rules/steps.md / skills。"""

import os
import subprocess
import sys
import unittest

from framework.tests.util import RepoTest


class HostsTest(RepoTest):
    def test_render(self):
        root = self.copy()
        proc = subprocess.run([sys.executable, "script/framework.py", "hosts"],
                              cwd=root, env=dict(os.environ, ADF_ROOT=root),
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        agents = open(os.path.join(root, "AGENTS.md"), encoding="utf-8").read()
        self.assertIn("| 16 | 最终准出与验证签核 |", agents)
        steps = open(os.path.join(root, "rules", "steps.md"), encoding="utf-8").read()
        self.assertIn("生成物，请勿手改", steps)
        for role in ("v_plan", "v_env", "v_rand", "v_refm", "v_ral", "v_cov",
                     "v_regress", "v_gls", "v_signoff", "host_plan", "host_run"):
            self.assertTrue(os.path.isfile(os.path.join(root, "skills", role, "SKILL.md")), role)
