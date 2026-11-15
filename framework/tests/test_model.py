# 作者：vick
# 邮箱：ykun@yk9811.com

"""flow_model / 闸门注册表 / 章节模型的静态一致性。"""

import unittest

from framework import flow
from framework.gates import run as gate_run
from framework.gates.docs import load_chapter_model


class ModelTest(unittest.TestCase):
    def test_sixteen_stops(self):
        ids = sorted(flow.stop_ids())
        self.assertEqual(ids, list(range(1, 17)))

    def test_stop_fields(self):
        for stop in flow.load()["stops"]:
            for key in ("id", "step", "name", "stage", "depends_on", "role",
                        "gates", "review", "blocked_by_items", "product"):
                self.assertIn(key, stop, "停点 %s 缺 %s" % (stop.get("id"), key))
            flow.stage_of_stop(stop["id"])
            self.assertIn(flow.stop_review(stop["id"]), flow.STOP_REVIEWS)

    def test_milestones(self):
        mids = [m["id"] for m in flow.milestones()]
        self.assertEqual(mids, ["MV1", "MV2", "MV3"])
        covered = set()
        for m in flow.milestones():
            covered.update(int(x) for x in m["covers"])
        self.assertEqual(covered, set(range(1, 17)))
        self.assertTrue([m for m in flow.milestones() if m.get("terminal")][-1]["id"] == "MV3")

    def test_done_ownership_covers_all(self):
        auto = {int(x) for x in flow.action("stop_done_auto")["stops"]}
        ms = {int(x) for x in flow.action("stop_done_milestone")["stops"]}
        self.assertEqual(auto | ms, set(range(1, 17)))
        self.assertFalse(auto & ms)

    def test_every_gate_registered(self):
        known = gate_run.known_gates()
        for stop in flow.load()["stops"]:
            for name in stop.get("gates") or []:
                self.assertIn(name, known, "停点 %s 的闸门 %s 未注册" % (stop["id"], name))

    def test_chapters_cover_stops(self):
        model = load_chapter_model()
        folders = {doc["folder"] for doc in model["documents"]}
        self.assertIn("vplan_doc", folders)
        for doc in model["documents"]:
            self.assertTrue(doc.get("match"), "doc %s 缺 match" % doc.get("id"))
            self.assertTrue(doc.get("chapters"))
        for key in ("功能点清单", "用例规划", "组件说明书", "检查器与比对节点",
                    "对账表", "方法矩阵", "追溯矩阵"):
            self.assertIn(key, model["columns"])

    def test_unknown_gate_fails_closed(self):
        from unittest import mock
        from framework.gates.run import _run_gates
        model = flow.load()
        stop = model["by_id"][1]
        stop["gates"] = ["no_such_gate"]
        with mock.patch("framework.gates.run.flow.load", return_value=model), \
                mock.patch("framework.engine.stale_stops", return_value=[]):
            findings = _run_gates("/tmp/nonexistent-root", "demo", 1,
                                  {"problems": [], "items": [], "stops": []})
        self.assertTrue(any(item.get("rule") == "model" for item in findings))
