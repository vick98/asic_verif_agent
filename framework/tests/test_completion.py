# 作者：vick
# 邮箱：ykun@yk9811.com

"""停点 1 的最小闭环：交付包 + vplan + 审查记录 → tick 自动完成。"""

import unittest

from framework.tests.util import RepoTest, doc, make_handoff, review_report, write
import os


VPLAN = doc("demo 验证计划", [
    ("验证范围与不验证范围", "验证 demo_dut 的功能；不验证模拟部分，理由：由模拟团队覆盖。"),
    ("功能点清单",
     "| VP-ID | 功能点 | 来源 | 模块 | 风险 | 验证引擎 | 通过准则 | 覆盖 bin |\n"
     "|---|---|---|---|---|---|---|---|\n"
     "| VP-DEMO-001 | 复位释放后输出有效 | A001 | demo_dut | 高 | scb | scb 比对 + sva | cg_demo.basic |"),
    ("风险与验证引擎", "复位、边界值、随机配置。"),
    ("输入追溯", "VP-DEMO-001 ← A001（强约束）。"),
])
INPUT = doc("demo 验证输入", [
    ("输入清单", "| 类型 | 包内路径 | 摘要 | 说明 |\n|---|---|---|---|\n| info | docs/info_input/demo_info_overview.md | x | 信息总览 |"),
    ("可信度", "强约束：A001。"),
    ("与开发框架映射", "A001 → 功能点 VP-DEMO-001；开发侧 timing_sys。"),
    ("验证关注点", "复位、输出有效、边界。"),
    ("冲突与未决项", "无冲突。"),
])


class CompletionTest(RepoTest):
    def test_stop1_completes_after_package_docs_and_review(self):
        root = self.copy()
        from framework.state import init_sys, state_read
        from framework.engine import tick_report, review_record
        from framework.tests import util
        init_sys(root, "demo")
        make_handoff(root, "demo")
        write(os.path.join(root, "demo", "input", "demo_input.md"), INPUT)
        write(os.path.join(root, "demo", "vplan_doc", "demo_vplan.md"), VPLAN)
        report = util.review_report(root, "demo", 1)
        review_record(root, "demo", 1, author="a", reviewer="b", report=report)
        tick_report(root, "demo")
        state = state_read(root, "demo")
        self.assertEqual(state["stops"][0]["state"], "完成（审核通过）")
        self.assertEqual(state["stops"][1]["state"], "进行中")
