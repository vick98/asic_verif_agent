# 作者：vick
# 邮箱：ykun@yk9811.com

"""交付包闸门：完整包通过、篡改被 HD2 拒绝、包级别与停点匹配。"""

import os
import unittest

from framework.tests.util import RepoTest, make_handoff, write


class HandoffGateTest(RepoTest):
    def _base(self):
        root = self.copy()
        from framework.state import init_sys
        init_sys(root, "demo")
        return root, os.path.join(root, "demo")

    def test_valid_plan_package_passes(self):
        root, base = self._base()
        make_handoff(root, "demo", "plan")
        from framework.gates import handoff
        findings = handoff.scan(root, "demo", {"id": 1}, {}, base)
        self.assertEqual([f for f in findings if f.get("level") != "hint"], [], findings)

    def test_tampered_package_rejected(self):
        root, base = self._base()
        pkg_id = make_handoff(root, "demo", "plan", broken=True)
        from framework.gates import handoff
        findings = handoff.scan(root, "demo", {"id": 1}, {}, base)
        self.assertTrue(any(item["rule"] == "HD2" for item in findings), findings)

    def test_plan_package_cannot_be_used_for_rtl_stop(self):
        root, base = self._base()
        make_handoff(root, "demo", "plan")
        from framework.gates import handoff
        findings = handoff.scan(root, "demo", {"id": 12}, {}, base)
        rules = {item["rule"] for item in findings}
        self.assertIn("HD6", rules)
        self.assertIn("HD3", rules)

    def test_missing_handoff_declaration(self):
        root, base = self._base()
        from framework.gates import handoff
        findings = handoff.scan(root, "demo", {"id": 1}, {}, base)
        self.assertTrue(any(item["rule"] == "HD0" for item in findings))
