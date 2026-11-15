# 作者：vick
# 邮箱：ykun@yk9811.com

"""handoff_export.py / handoff_check.py 的最小可执行验收。"""

import os
import subprocess
import sys
import tempfile
import unittest

from framework.tests.util import write


def _dev_root(parent):
    root = os.path.join(parent, "dev")
    write(os.path.join(root, "info_input", "dev_info_overview.md"),
          "# info\n\n## 2. 输入文档\n\n| 编号 | 文件 | 要点 | 可信度 | 备注 |\n"
          "|---|---|---|---|---|\n| A001 | spec | 功能 | 强约束 | |\n")
    write(os.path.join(root, "flow_doc", "dev_flow.md"),
          "# flow\n\n## 2. 节点表\n\n| 数据节点 | 对应步骤 | 来源 |\n|---|---|---|\n| n1 | s1 | A001 |\n")
    write(os.path.join(root, "plan_doc", "dev_plan.md"),
          "# plan\n\n## 2. 模块划分\n\n| 模块名 | 模块类型 | 来源 |\n|---|---|---|\n| dev_dut | leaf | A001 |\n")
    write(os.path.join(root, "spec_doc", "dev_spec.md"),
          "# spec\n\n## 2. 端口表\n\n| 名字 | 方向 | 位宽 | 时钟域 | 说明 | 来源 |\n"
          "|---|---|---|---|---|---|\n| clk | input | 1 | clk | 时钟 | A001 |\n")
    write(os.path.join(root, "rtl", "dev_top.sv"), "module dev_top; endmodule\n")
    return root


class HandoffExportTest(unittest.TestCase):
    def test_export_then_check(self):
        parent = tempfile.mkdtemp(prefix="uvm-handoff-")
        try:
            dev = _dev_root(parent)
            out = os.path.join(parent, "handoff")
            proc = subprocess.run(
                [sys.executable, "tools/handoff_export.py", "--dev-root", dev,
                 "--level", "rtl", "--out", out],
                cwd=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            pkg = proc.stdout.strip().splitlines()[-1]
            proc = subprocess.run([sys.executable, "tools/handoff_check.py", pkg],
                                  cwd=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("结论：通过", proc.stdout)
        finally:
            import shutil
            shutil.rmtree(parent, ignore_errors=True)
