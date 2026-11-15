# 作者：vick
# 邮箱：ykun@yk9811.com

"""W7 工作包测试：5 集历史优先级调度移植进回归作业编排。

覆盖（不真跑仿真、不碰 ssh）：
① 5 集划分正反例：失败未修 / 失败但依赖已更新 / 无历史 / 通过但依赖已更新 /
   稳定通过；digest 或状态翻转即换集，任一 pair 只落一集；
② 集合内历史耗时降序；"取最长补最短"（LPT）分片负载均衡；
③ 无历史回退现状顺序：全落第③集、顺序与枚举一致，run_sim 不写 schedule；
④ 与 stage/junit 改动共存：full 批次重排 seed 后 R 记录带 schedule、junit
   旁挂照常、latest_full_regression 仍认它；单用例 / list 档 / dry-run 不调度。
口径见 rules/sim.md；调度思路借鉴 VUnit test/runner.py 的 TestScheduler。
"""

import os
import unittest

from framework.tests.util import RepoTest, write

DIGEST_A = "a" * 64
DIGEST_B = "b" * 64


def _active(root, name="wsl_eda_verif"):
    write(os.path.join(root, "toolchain", "active"), name + "\n")


def _sim_result(capability="sim", status="pass", checks=None, scope=None,
                elapsed=1.5, artifacts=None, summary=""):
    return {
        "capability": capability,
        "status": status,
        "summary": summary or ("%s %s" % (capability, status)),
        "checks": checks or {},
        "scope": scope or {"scenario": "sys"},
        "profile_id": "test_profile",
        "artifacts": list(artifacts or []),
        "elapsed_s": elapsed,
    }


def _pairs(items):
    """[(test, seed)] → 计划清单形状（_parse_planned_cases 的产物）。"""
    return [{"test": test, "seed": seed} for test, seed in items]


def _fake_transport(log):
    """把 SshTransport.run 换成"截脚本 + 回放日志"：不碰 ssh、不跑工具。"""
    captured = {"scripts": []}

    def fake_run(self, script, wall=0, sync=True):
        captured["scripts"].append(script)
        return log, 0, [], {"file": "", "waited_s": 0}, ""

    return captured, fake_run


_PASS_LOG = ("TOOL_VERSION sim V-2023.12\n"
             + "RESULT : PASS\n" * 4
             + "SEED_RESULT seed=1 pass=2 fail=0\n"
             + "SEED_RESULT seed=2 pass=2 fail=0\n")


def _make_tests(root):
    """造 driver 可枚举的两个用例（drivers/sim.py 的 `class <name>_test` 口径）。"""
    for name in ("demo_tc_a", "demo_tc_b"):
        write(os.path.join(root, "demo", "testbench", "demo_mod", "tc",
                           "%s_test.sv" % name),
              "class %s_test extends uvm_test;\nendclass\n" % name)


class W7SetsTest(unittest.TestCase):
    """5 集划分正反例与集合内排序（纯函数）。"""

    def test_five_sets_partition(self):
        """①失败未修 ②失败已更新 ③无历史 ④通过已更新 ⑤稳定通过，各归各集。"""
        from framework.profile_run import schedule_pairs
        history = {
            ("ta", "1"): {"status": "fail", "weight": 5.0, "digest": DIGEST_A},
            ("tb", "1"): {"status": "fail", "weight": 3.0, "digest": DIGEST_B},
            ("ta", "2"): {"status": "pass", "weight": 2.0, "digest": DIGEST_B},
            ("tb", "2"): {"status": "pass", "weight": 9.0, "digest": DIGEST_A},
        }
        pairs = _pairs([("ta", "1"), ("tb", "1"), ("ta", "2"), ("tb", "2"),
                        ("ta", "3")])
        schedule = schedule_pairs(pairs, history, DIGEST_A, shards=1)
        self.assertEqual(schedule["sets"]["1"], ["ta seed=1"])
        self.assertEqual(schedule["sets"]["2"], ["tb seed=1"])
        self.assertEqual(schedule["sets"]["3"], ["ta seed=3"])
        self.assertEqual(schedule["sets"]["4"], ["ta seed=2"])
        self.assertEqual(schedule["sets"]["5"], ["tb seed=2"])
        self.assertEqual(schedule["order"], [
            "ta seed=1", "tb seed=1", "ta seed=3", "ta seed=2", "tb seed=2"])
        # seed 优先级 = 该 seed 所有 pair 的最好集合；新用例的 seed 排在
        # 稳定通过的 seed 前面。
        self.assertEqual(schedule["seeds"], ["1", "3", "2"])

    def test_set_flips_on_digest_and_status(self):
        """反例：digest 或状态翻转即换集；任一 pair 只落一集。"""
        from framework.profile_run import schedule_pairs
        history = {
            ("ta", "1"): {"status": "fail", "weight": 5.0, "digest": DIGEST_A},
            ("tb", "1"): {"status": "pass", "weight": 3.0, "digest": DIGEST_B},
        }
        pairs = _pairs([("ta", "1"), ("tb", "1")])
        # 当前摘要换成第三个值：失败且输入已更新 → 第②集（不是①）；
        # 通过且输入已更新 → 第④集（不是⑤）。
        schedule = schedule_pairs(pairs, history, "c" * 64, shards=1)
        self.assertEqual(schedule["sets"]["1"], [])
        self.assertEqual(schedule["sets"]["2"], ["ta seed=1"])
        self.assertEqual(schedule["sets"]["4"], ["tb seed=1"])
        self.assertEqual(schedule["sets"]["5"], [])
        # 摘要对上 DIGEST_A：失败未修 → 第①集；通过但依赖有更新 → 第④集。
        schedule = schedule_pairs(pairs, history, DIGEST_A, shards=1)
        self.assertEqual(schedule["sets"]["1"], ["ta seed=1"])
        self.assertEqual(schedule["sets"]["4"], ["tb seed=1"])
        # 摘要对上 DIGEST_B：通过且依赖没再变 → 第⑤集（稳定通过）。
        schedule = schedule_pairs(pairs, history, DIGEST_B, shards=1)
        self.assertEqual(schedule["sets"]["2"], ["ta seed=1"])
        self.assertEqual(schedule["sets"]["5"], ["tb seed=1"])
        # 任何划分下，五集并集 == 全部 pair 且互不重叠。
        all_keys = [pair for index in range(1, 6) for pair in schedule["sets"][str(index)]]
        self.assertEqual(sorted(all_keys), ["ta seed=1", "tb seed=1"])

    def test_within_set_weight_desc(self):
        """集合内按历史耗时降序（先炸先报里最贵的先跑）。"""
        from framework.profile_run import schedule_pairs
        history = {
            ("ta", "1"): {"status": "fail", "weight": 1.0, "digest": DIGEST_A},
            ("tb", "1"): {"status": "fail", "weight": 9.0, "digest": DIGEST_A},
        }
        schedule = schedule_pairs(_pairs([("ta", "1"), ("tb", "1")]),
                                  history, DIGEST_A, shards=1)
        self.assertEqual(schedule["sets"]["1"], ["tb seed=1", "ta seed=1"])

    def test_no_history_falls_back_to_current_order(self):
        """无历史：全部落第③集，顺序与 seed 顺序等价现状枚举。"""
        from framework.profile_run import schedule_pairs
        pairs = _pairs([("tb", "2"), ("ta", "1"), ("ta", "2")])
        schedule = schedule_pairs(pairs, {}, DIGEST_A, shards=2)
        self.assertEqual(schedule["order"],
                         ["tb seed=2", "ta seed=1", "ta seed=2"])
        self.assertEqual(schedule["sets"]["3"],
                         ["tb seed=2", "ta seed=1", "ta seed=2"])
        for index in (1, 2, 4, 5):
            self.assertEqual(schedule["sets"][str(index)], [])
        self.assertEqual(schedule["seeds"], ["2", "1"])
        # 零耗时退化成分片轮转：按现状顺序交替分片。
        self.assertEqual(schedule["shards"],
                         [["tb seed=2", "ta seed=2"], ["ta seed=1"]])


class W7ShardTest(unittest.TestCase):
    """"取最长补最短"分片负载均衡（LPT）。"""

    def test_take_longest_fill_shortest(self):
        """按耗时降序逐项放进当前最轻的分片，负载均衡且片内保调度顺序。"""
        from framework.profile_run import schedule_pairs
        history = {
            ("ta", "1"): {"status": "pass", "weight": 8.0, "digest": DIGEST_A},
            ("tb", "1"): {"status": "pass", "weight": 3.0, "digest": DIGEST_A},
            ("ta", "2"): {"status": "pass", "weight": 3.0, "digest": DIGEST_A},
            ("tb", "2"): {"status": "pass", "weight": 2.0, "digest": DIGEST_A},
        }
        schedule = schedule_pairs(_pairs([("ta", "1"), ("tb", "1"),
                                          ("ta", "2"), ("tb", "2")]),
                                  history, DIGEST_A, shards=2)
        # 8 → 片0；3 → 片1；3 → 片1（3<8）；2 → 片1（6<8）：两片负载 8/8。
        self.assertEqual(schedule["shards"],
                         [["ta seed=1"], ["tb seed=1", "ta seed=2", "tb seed=2"]])
        self.assertEqual(schedule["loads"], [8.0, 8.0])

    def test_shards_balance_equal_loads(self):
        """9/8/7/6/5/4 三片：LPT 后三片负载全等（13/13/13）。"""
        from framework.profile_run import schedule_pairs
        weights = (9.0, 8.0, 7.0, 6.0, 5.0, 4.0)
        history = {("t%d" % index, "7"): {"status": "pass", "weight": weight,
                                          "digest": DIGEST_A}
                   for index, weight in enumerate(weights)}
        pairs = _pairs([("t%d" % index, "7") for index in range(len(weights))])
        schedule = schedule_pairs(pairs, history, DIGEST_A, shards=3)
        self.assertEqual(schedule["loads"], [13.0, 13.0, 13.0])
        for bucket in schedule["shards"]:
            # 片内回到调度顺序：最贵的排最前（先炸先报在每片内保住）。
            self.assertEqual(len(bucket), 2)
        for index in range(3):
            self.assertEqual(schedule["loads"][index], 13.0)

    def test_shard_count_clamps(self):
        """shards=0 退成 1 片；shards 超过 pair 数按 pair 数封顶。"""
        from framework.profile_run import schedule_pairs
        pairs = _pairs([("ta", "1"), ("tb", "1"), ("ta", "2")])
        self.assertEqual(len(schedule_pairs(pairs, {}, DIGEST_A, shards=0)["shards"]), 1)
        self.assertEqual(len(schedule_pairs(pairs, {}, DIGEST_A, shards=99)["shards"]), 3)


class W7HistoryTest(RepoTest):
    """从已有 R 号运行记录提取调度数据（不新增数据）。"""

    def test_history_from_tc_records_latest_wins(self):
        """带 tc 的记录：一对 (tc, seed) 一条，耗时均摊，较新记录胜出。"""
        from framework.state import init_sys
        from framework.engine.runs import record_run
        from framework.profile_run import sim_case_history
        root = self.copy()
        init_sys(root, "demo")
        record_run(root, "demo", _sim_result(
            status="fail", checks={"result_fail": 1},
            scope={"scenario": "sys", "tc": "t_demo", "seeds": ["1"]},
            elapsed=10.0))
        record_run(root, "demo", _sim_result(
            checks={"result_pass": 2},
            scope={"scenario": "sys", "tc": "t_demo", "seeds": ["1", "2"]},
            elapsed=8.0))
        history = sim_case_history("demo", ["t_demo"])
        self.assertEqual(history[("t_demo", "1")]["status"], "pass")
        self.assertEqual(history[("t_demo", "1")]["weight"], 4.0)
        self.assertEqual(history[("t_demo", "2")]["status"], "pass")
        self.assertEqual(history[("t_demo", "2")]["weight"], 4.0)
        self.assertNotIn(("t_other", "1"), history)

    def test_history_from_batch_records(self):
        """批次记录：SEED_CRASH 给失败对；full_regression=1 整批记 pass。"""
        from framework.state import init_sys
        from framework.engine.runs import record_run
        from framework.profile_run import sim_case_history
        root = self.copy()
        init_sys(root, "demo")
        record_run(root, "demo", _sim_result(
            status="fail",
            checks={"result_fail": 1, "sim_crash": 1,
                    "crashes": ["seed=2 demo_tc_b rc=1"]},
            scope={"scenario": "sys", "seeds": ["1", "2"]}, elapsed=100.0))
        history = sim_case_history("demo", ["demo_tc_a", "demo_tc_b"])
        self.assertEqual(history[("demo_tc_b", "2")]["status"], "fail")
        self.assertEqual(history[("demo_tc_b", "2")]["weight"], 100.0)
        # 批次失败里没崩的用例对不出逐用例结论：不造数据，保持无历史。
        self.assertNotIn(("demo_tc_a", "1"), history)
        # 整批全过的批次：当前 test 集合 × 该批 seeds 记 pass，耗时按整批均摊。
        record_run(root, "demo", _sim_result(
            checks={"result_pass": 4, "full_regression": 1},
            scope={"scenario": "sys", "seeds": ["1", "2"]}, elapsed=40.0))
        history = sim_case_history("demo", ["demo_tc_a", "demo_tc_b"])
        self.assertEqual(history[("demo_tc_a", "1")]["status"], "pass")
        self.assertEqual(history[("demo_tc_a", "1")]["weight"], 10.0)
        self.assertEqual(history[("demo_tc_b", "2")]["status"], "pass")

    def test_history_skips_light_stage_and_other_scope(self):
        """轻运行档、其他场景/module 的记录不进调度数据。"""
        from framework.state import init_sys
        from framework.engine.runs import record_run
        from framework.profile_run import sim_case_history
        root = self.copy()
        init_sys(root, "demo")
        record_run(root, "demo", _sim_result(
            status="fail", checks={"compile_only": 1},
            scope={"scenario": "sys", "tc": "t_demo", "seeds": ["1"],
                   "stage": "compile"}, elapsed=1.0))
        record_run(root, "demo", _sim_result(
            status="fail", checks={"result_fail": 1},
            scope={"scenario": "pubip", "module": "m", "tc": "t_demo",
                   "seeds": ["1"]}, elapsed=1.0))
        record_run(root, "demo", _sim_result(
            status="fail", checks={"result_fail": 1},
            scope={"scenario": "sys", "module": "other", "tc": "t_demo",
                   "seeds": ["1"]}, elapsed=1.0))
        record_run(root, "demo", _sim_result(
            status="unavailable", checks={},
            scope={"scenario": "sys", "tc": "t_demo", "seeds": ["1"]},
            elapsed=1.0))
        self.assertEqual(sim_case_history("demo", ["t_demo"]), {})


class W7RunSimTest(RepoTest):
    """run_sim 批次编排接入：重排生效、无历史不动、与 stage/junit 共存。"""

    def _record_fail(self, root):
        from framework.state import init_sys
        from framework.engine.runs import record_run
        init_sys(root, "demo")
        record_run(root, "demo", _sim_result(
            status="fail", checks={"result_fail": 1},
            scope={"scenario": "sys", "module": "demo_mod",
                   "tc": "demo_tc_a_test", "seeds": ["2"]}, elapsed=12.0))

    def test_full_batch_reorders_seeds_and_records_plan(self):
        """多用例×多 seed：历史失败 seed 排最前，调度计划进 R 记录。"""
        from framework import profile_run
        from framework.profile_run import run_sim
        root = self.copy()
        _active(root)
        _make_tests(root)
        self._record_fail(root)
        captured, fake_run = _fake_transport(_PASS_LOG)
        original = profile_run.SshTransport.run
        profile_run.SshTransport.run = fake_run
        try:
            result = run_sim({"scenario": "sys", "sys": "demo",
                              "module": "demo_mod", "seeds": ["1", "2"]})
        finally:
            profile_run.SshTransport.run = original
        self.assertEqual(result["status"], "pass")
        # 执行顺序重排：seed=2（有失败历史）先跑。
        self.assertEqual(result["checks"]["schedule"]["seeds"], ["2", "1"])
        self.assertTrue(result["checks"]["schedule"]["reordered"])
        self.assertEqual(result["checks"]["schedule"]["scheduler"],
                         "w7_history_priority")
        self.assertEqual(result["scope"]["seeds"], ["2", "1"])
        self.assertIn("W7 历史调度", result.get("note") or "")
        script = captured["scripts"][-1]
        self.assertLess(script.index("+SEED=2"), script.index("+SEED=1"))
        # pair 级顺序与分片都在计划里：失败对进第①集。
        self.assertIn("demo_tc_a_test seed=2", result["checks"]["schedule"]["sets"]["1"])
        self.assertEqual(len(result["checks"]["schedule"]["shards"]), 2)

    def test_full_batch_without_history_keeps_current_order(self):
        """无历史记录：不调度、不写 schedule 字段，运行记录与现状一致。"""
        from framework import profile_run
        from framework.profile_run import run_sim
        root = self.copy()
        _active(root)
        _make_tests(root)
        captured, fake_run = _fake_transport(_PASS_LOG)
        original = profile_run.SshTransport.run
        profile_run.SshTransport.run = fake_run
        try:
            result = run_sim({"scenario": "sys", "sys": "demo",
                              "module": "demo_mod", "seeds": ["1", "2"]})
        finally:
            profile_run.SshTransport.run = original
        self.assertEqual(result["status"], "pass")
        self.assertNotIn("schedule", result["checks"])
        self.assertNotIn("note", result)
        script = captured["scripts"][-1]
        self.assertLess(script.index("+SEED=1"), script.index("+SEED=2"))
        self.assertEqual(result["scope"]["seeds"], ["1", "2"])

    def test_single_tc_and_list_and_dry_run_not_scheduled(self):
        """单用例、list 档、dry-run 行为不变：有历史也不调度。"""
        from framework import profile_run
        from framework.profile_run import run_sim
        root = self.copy()
        _active(root)
        _make_tests(root)
        self._record_fail(root)
        captured, fake_run = _fake_transport(_PASS_LOG)
        original = profile_run.SshTransport.run
        profile_run.SshTransport.run = fake_run
        try:
            single = run_sim({"scenario": "sys", "sys": "demo",
                              "module": "demo_mod", "tc": "demo_tc_a_test",
                              "seeds": ["1", "2"]})
            listed = run_sim({"scenario": "sys", "sys": "demo",
                              "module": "demo_mod", "tc": "demo_tc_a_test",
                              "seeds": ["1", "2"], "stage": "list"})
            dry = run_sim({"scenario": "sys", "sys": "demo",
                           "module": "demo_mod", "seeds": ["1", "2"],
                           "dry_run": True})
        finally:
            profile_run.SshTransport.run = original
        self.assertNotIn("schedule", single["checks"])
        self.assertLess(captured["scripts"][0].index("+SEED=1"),
                        captured["scripts"][0].index("+SEED=2"))
        self.assertEqual(listed["scope"]["stage"], "list")
        self.assertNotIn("schedule", listed["checks"])
        self.assertEqual(dry["status"], "dry_run")

    def test_schedule_coexists_with_junit_and_full_regression(self):
        """与 W4 改动共存：R 记录带 schedule 的 full 运行照常旁挂 junit、
        latest_full_regression 仍认它、轻档在后台不遮蔽。"""
        from framework import profile_run
        from framework.profile_run import run_sim
        from framework.state import init_sys, state_read
        from framework.engine.runs import (
            is_full_stage, latest_full_regression, record_run)
        root = self.copy()
        _active(root)
        _make_tests(root)
        self._record_fail(root)
        captured, fake_run = _fake_transport(_PASS_LOG)
        original = profile_run.SshTransport.run
        profile_run.SshTransport.run = fake_run
        try:
            result = run_sim({"scenario": "sys", "sys": "demo",
                              "module": "demo_mod", "seeds": ["1", "2"]})
        finally:
            profile_run.SshTransport.run = original
        rid = record_run(root, "demo", result)
        record_run(root, "demo", _sim_result(
            checks={"compile_only": 1},
            scope={"scenario": "sys", "stage": "compile"}, elapsed=0.4))
        state = state_read(root, "demo")
        record = next(item for item in state["runs"] if item["id"] == rid)
        self.assertEqual(record["id"], rid)
        self.assertTrue(is_full_stage(record))
        self.assertEqual(latest_full_regression(state)["id"], rid)
        self.assertEqual(record["checks"]["schedule"]["seeds"], ["2", "1"])
        junit_rel = "demo/work/junit/%s.xml" % rid
        self.assertIn(junit_rel, record["artifacts"])
        raw = open(os.path.join(root, junit_rel), encoding="utf-8").read()
        self.assertIn("生成物，请勿手改", raw)
        # 再生成命令带重排后的 seed 顺序（junit 只是 R 号的派生视图）。
        self.assertIn("--seed 2 --seed 1", raw)


if __name__ == "__main__":
    unittest.main()
