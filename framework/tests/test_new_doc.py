# 作者：vick
# 邮箱：ykun@yk9811.com

"""new-doc 为验证文档生成章节骨架。"""

import os
import subprocess
import sys
import unittest

from framework.tests.util import RepoTest


def run(root, *args):
    return subprocess.run([sys.executable, "script/framework.py", *args],
                          cwd=root, env=dict(os.environ, ADF_ROOT=root),
                          capture_output=True, text=True)


class NewDocTest(RepoTest):
    def test_vplan_skeleton(self):
        root = self.copy()
        self.assertEqual(run(root, "init", "demo").returncode, 0)
        proc = run(root, "new-doc", "demo", "--stop", "1")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        path = os.path.join(root, "demo", "vplan_doc", "demo_vplan.md")
        text = open(path, encoding="utf-8").read()
        self.assertIn("## 2. 验证范围与不验证范围", text)
        self.assertIn("## 3. 功能点清单", text)
        self.assertNotIn("## 1.", text)

    def test_env_arch_skeleton_with_name(self):
        root = self.copy()
        self.assertEqual(run(root, "init", "demo").returncode, 0)
        proc = run(root, "new-doc", "demo", "--stop", "2", "--name", "env_arch")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        path = os.path.join(root, "demo", "env_doc", "demo_env_arch.md")
        self.assertTrue(os.path.isfile(path))
        text = open(path, encoding="utf-8").read()
        self.assertIn("## 2. DUT 顶层与层次", text)

    def test_docs_gate_reports_placeholders_not_missing_chapters(self):
        root = self.copy()
        self.assertEqual(run(root, "init", "demo").returncode, 0)
        self.assertEqual(run(root, "new-doc", "demo", "--stop", "1").returncode, 0)
        proc = run(root, "gate", "demo", "--stop", "1")
        self.assertIn("S7", proc.stdout + proc.stderr)
        self.assertNotIn("S1", proc.stdout)
