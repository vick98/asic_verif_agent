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
        proc = run(root, "new-doc", "demo", "--stop", "2")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        path = os.path.join(root, "demo", "vplan_doc", "demo_vplan.md")
        text = open(path, encoding="utf-8").read()
        self.assertIn("## 2. 验证范围与不验证范围", text)
        self.assertIn("## 3. 功能点清单", text)
        self.assertNotIn("## 1.", text)

    def test_env_arch_skeleton_with_name(self):
        root = self.copy()
        self.assertEqual(run(root, "init", "demo").returncode, 0)
        # 环境架构属于行 4（UVM 环境架构与平台骨架）；--name 允许带子目录定位产物。
        proc = run(root, "new-doc", "demo", "--stop", "4", "--name", "env_doc/demo_env_arch")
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
        # 停点 1 的产物是输入验收登记（input_review），骨架章节由 new-doc 生成。
        self.assertIn("S7", proc.stdout + proc.stderr)
        self.assertNotIn("S1", proc.stdout)

    def test_name_cannot_escape_instance(self):
        root = self.copy()
        self.assertEqual(run(root, "init", "demo").returncode, 0)
        escape_name = "../../dsh_new_doc_escape"
        escape_path = os.path.abspath(os.path.join(root, "demo", escape_name + ".md"))
        for bad_name in (escape_name, os.path.join(root, "absolute")):
            proc = run(root, "new-doc", "demo", "--stop", "4",
                       "--name", bad_name, "--force")
            self.assertNotEqual(proc.returncode, 0, bad_name)
            self.assertIn("越出验证实例", proc.stdout + proc.stderr)
        self.assertFalse(os.path.exists(escape_path))
        self.assertFalse(os.path.exists(os.path.join(root, "absolute.md")))
