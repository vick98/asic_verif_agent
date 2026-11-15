# 作者：vick
# 邮箱：ykun@yk9811.com

"""W4 工作包测试：run 轻运行档（stage）+ R 号旁挂 junit 派生物。

覆盖（不真跑仿真、不碰 ssh）：
① run_sim 的 stage 白名单；dry-run 脚本形状——compile/elaborate 档没有
   ./simv 执行行，full（缺省）行为不变；
② list 档不执行任何工具，产出"将执行的用例×seed"计划清单并落 sim_list.log；
③ judge 的 list_only 分支；
④ record_run：轻运行档 R 记录带 scope.stage；latest_full_regression 显式
   跳过 stage≠full 的记录（口径见 rules/sim.md）；
⑤ junit 旁挂：落点跟随运行目录约定、头部标"生成物，请勿手改"并带再生成
   命令、testsuite/testcase 内容用假运行结果构造、登记进 artifacts。
"""

import os
import unittest
import xml.etree.ElementTree as ET

from framework.tests.util import RepoTest, write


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


class W4StageTest(RepoTest):
    # ------------------------------------------------------------ stage 白名单
    def test_unknown_stage_is_error_result(self):
        """--stage 取值白名单之外翻成 error 运行记录，不崩栈。"""
        root = self.copy()
        _active(root)
        from framework.profile_run import run_sim
        result = run_sim({"scenario": "sys", "sys": "demo", "module": "demo_mod",
                          "stage": "compile,elaborate"})
        self.assertEqual(result["status"], "error")
        self.assertIn("--stage", result["summary"])

    def test_judge_list_only_branch(self):
        """list 档判据：清单非空 pass，空清单 error；full 口径不受影响。"""
        from framework.profile_run import judge
        self.assertEqual(judge("sim", {"list_only": 1, "planned_cases": ["t seed=1"]}), "pass")
        self.assertEqual(judge("sim", {"list_only": 1}), "error")
        self.assertEqual(judge("sim", {"result_pass": 1}), "pass")

    # ------------------------------------------------- dry-run 脚本形状
    def test_dry_run_light_stage_has_no_simv_execution(self):
        """compile/elaborate 档只编译：脚本有编译行、没有 ./simv 执行行。"""
        root = self.copy()
        _active(root)
        from framework.profile_run import run_sim
        for stage in ("compile", "elaborate"):
            result = run_sim({"scenario": "sys", "sys": "demo", "module": "demo_mod",
                              "tc": "demo_tc_ok", "seed": "1", "stage": stage,
                              "dry_run": True})
            self.assertEqual(result["status"], "dry_run", stage)
            self.assertIn("COMPILE_FAIL", result["summary"], stage)
            self.assertNotIn("./simv", result["summary"], stage)
            self.assertNotIn("TEST_RUN", result["summary"], stage)

    def test_dry_run_full_default_unchanged(self):
        """缺省（full）行为不变：脚本仍含 ./simv 执行行。"""
        root = self.copy()
        _active(root)
        from framework.profile_run import run_sim
        result = run_sim({"scenario": "sys", "sys": "demo", "module": "demo_mod",
                          "tc": "demo_tc_ok", "seed": "1", "dry_run": True})
        self.assertEqual(result["status"], "dry_run")
        self.assertIn("./simv", result["summary"])
        self.assertIn("TEST_RUN", result["summary"])

    # ------------------------------------------------------- list 档
    def test_list_stage_plans_without_execution(self):
        """list 档不执行任何工具：产出用例×seed 计划清单并落 sim_list.log。"""
        root = self.copy()
        _active(root)
        from framework.profile_run import run_sim
        result = run_sim({"scenario": "sys", "sys": "demo", "module": "demo_mod",
                          "tc": "demo_tc_ok", "seeds": ["1", "2"], "stage": "list"})
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["checks"]["list_only"], 1)
        self.assertIn("demo_tc_ok seed=1", result["checks"]["planned_cases"])
        self.assertIn("demo_tc_ok seed=2", result["checks"]["planned_cases"])
        self.assertEqual(result["scope"]["stage"], "list")
        log_rel = "demo/work/sim_list.log"
        self.assertIn(log_rel, result["artifacts"])
        self.assertTrue(os.path.isfile(os.path.join(root, log_rel)))

    def test_list_stage_falls_back_to_framework_enumeration(self):
        """脚本解析不出 TEST_RUN 时退回框架 tc 枚举口径（tc_list CASE-ID 优先）。"""
        root = self.copy()
        _active(root)
        from framework import profile_run
        original = profile_run._parse_planned_cases
        profile_run._parse_planned_cases = lambda script: []
        try:
            tb = os.path.join(root, "demo", "testbench", "demo_mod", "tc")
            write(os.path.join(tb, "demo_mod_tc_list.svh"),
                  "// CASE-DEMO-001 采样\n// CASE-DEMO-002 边界\n")
            result = profile_run.run_sim({"scenario": "sys", "sys": "demo",
                                          "module": "demo_mod", "seed": "7",
                                          "stage": "list"})
        finally:
            profile_run._parse_planned_cases = original
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["checks"]["planned_cases"],
                         ["CASE-DEMO-001 seed=7", "CASE-DEMO-002 seed=7"])

    # --------------------------------------- R 号 stage 标记与判据统计过滤
    def test_light_run_records_stage_and_full_filter(self):
        """轻运行档记 R 号且带 stage；latest_full_regression 只认全量口径。"""
        root = self.copy()
        from framework.state import init_sys, state_read
        from framework.engine.runs import (
            is_full_stage, latest_full_regression, record_run)
        init_sys(root, "demo")
        rid_full = record_run(root, "demo", _sim_result(
            checks={"result_pass": 4, "full_regression": 1}, elapsed=10.0))
        rid_light = record_run(root, "demo", _sim_result(
            checks={"compile_only": 1}, scope={"scenario": "sys", "stage": "compile"},
            elapsed=0.4))
        self.assertEqual(rid_full, "R001")
        self.assertEqual(rid_light, "R002")
        state = state_read(root, "demo")
        full_rec = state["runs"][0]
        light_rec = state["runs"][1]
        # full 档不带 stage 字段（缺省行为完全不变），按全量口径计。
        self.assertNotIn("stage", full_rec["scope"])
        self.assertTrue(is_full_stage(full_rec))
        self.assertEqual(light_rec["scope"]["stage"], "compile")
        self.assertFalse(is_full_stage(light_rec))
        self.assertEqual(light_rec["elapsed_s"], 0.4)
        # 轻档在后的最新记录不遮蔽真正的全量回归（W4 口径）。
        self.assertEqual(latest_full_regression(state)["id"], "R001")

    def test_light_run_without_full_evidence_is_not_full(self):
        """只有轻运行档时 latest_full_regression 返回 None，不拿轻档充数。"""
        root = self.copy()
        from framework.state import init_sys, state_read
        from framework.engine.runs import latest_full_regression, record_run
        init_sys(root, "demo")
        record_run(root, "demo", _sim_result(
            checks={"list_only": 1, "planned_cases": ["t seed=1"]},
            scope={"scenario": "sys", "stage": "list"}))
        record_run(root, "demo", _sim_result(
            checks={"compile_only": 1}, scope={"scenario": "sys", "stage": "elaborate"}))
        self.assertIsNone(latest_full_regression(state_read(root, "demo")))

    # -------------------------------------------------------- junit 旁挂
    def test_record_run_sidecars_junit_with_seed_results(self):
        """R 号落盘后旁挂 junit：逐 seed testcase、失败带 message、头部标注。"""
        root = self.copy()
        from framework.state import init_sys, state_read
        from framework.engine.runs import record_run
        init_sys(root, "demo")
        rid = record_run(root, "demo", _sim_result(
            status="fail",
            checks={"seed_results": {"1": {"pass": 2, "fail": 1},
                                     "2": {"pass": 3, "fail": 0}},
                    "crashes": ["seed=1 test=demo_tc_ok rc=1"]},
            scope={"scenario": "sys", "stage": "compile"}, elapsed=0.4))
        rel = "demo/work/junit/%s.xml" % rid
        path = os.path.join(root, rel)
        self.assertTrue(os.path.isfile(path))
        # 派生物登记进运行记录 artifacts（生成器与产物一起登记）。
        self.assertIn(rel, state_read(root, "demo")["runs"][0]["artifacts"])
        raw = open(path, encoding="utf-8").read()
        self.assertIn("生成物，请勿手改", raw)
        self.assertIn("junit 只是 R 号证据的派生物", raw)
        self.assertIn("<?uvf-gen python3 script/framework.py run sim --sys demo", raw)
        self.assertIn("--stage compile", raw)
        suite = ET.fromstring(raw.split("?>", 1)[1])
        self.assertEqual(suite.tag, "testsuite")
        self.assertEqual(suite.get("tests"), "2")
        self.assertEqual(suite.get("failures"), "1")
        self.assertEqual(float(suite.get("time")), 0.4)
        by_name = {case.get("name"): case for case in suite.findall("testcase")}
        failure = by_name["seed=1"].find("failure")
        self.assertIsNotNone(failure)
        self.assertIn("rc=1", failure.get("message"))
        self.assertIsNone(by_name["seed=2"].find("failure"))
        self.assertIsNone(by_name["seed=2"].find("error"))

    def test_record_run_junit_plain_run_and_pubip_path(self):
        """无逐 seed 数据整跑一条 testcase；pubip 落 pub_code/work/<m>/junit/。"""
        root = self.copy()
        from framework.state import init_sys
        from framework.engine.runs import record_run
        init_sys(root, "demo")
        rid = record_run(root, "demo", _sim_result(
            status="error", checks={}, scope={"scenario": "pubip", "module": "m"}))
        path = os.path.join(root, "pub_code", "work", "m", "junit", "%s.xml" % rid)
        self.assertTrue(os.path.isfile(path))
        suite = ET.parse(path).getroot()
        self.assertEqual(suite.get("errors"), "1")
        case = suite.find("testcase")
        self.assertEqual(case.get("name"), "sim")
        error = case.find("error")
        self.assertIsNotNone(error)
        self.assertIn("sim error", error.get("message"))

    def test_no_junit_flag_skips_sidecar(self):
        """result 带 no_junit 标记（CLI --no-junit 预留）时不旁挂、不登记。"""
        root = self.copy()
        from framework.state import init_sys, state_read
        from framework.engine.runs import record_run
        init_sys(root, "demo")
        result = _sim_result()
        result["no_junit"] = True
        rid = record_run(root, "demo", result)
        self.assertFalse(os.path.exists(os.path.join(
            root, "demo", "work", "junit", "%s.xml" % rid)))
        self.assertNotIn("junit/%s.xml" % rid,
                         state_read(root, "demo")["runs"][0]["artifacts"])

    def test_junit_pass_run_has_no_failure(self):
        """pass 的全量运行同样旁挂 junit，但没有 failure/error 元素。"""
        root = self.copy()
        from framework.state import init_sys
        from framework.engine.runs import latest_full_regression, record_run
        init_sys(root, "demo")
        rid = record_run(root, "demo", _sim_result(
            checks={"result_pass": 4, "full_regression": 1}))
        suite = ET.parse(os.path.join(root, "demo", "work", "junit",
                                      "%s.xml" % rid)).getroot()
        self.assertEqual(suite.get("failures"), "0")
        for case in suite.findall("testcase"):
            self.assertIsNone(case.find("failure"))
            self.assertIsNone(case.find("error"))
        self.assertIsNotNone(latest_full_regression(
            __import__("framework.state", fromlist=["state_read"]).state_read(root, "demo")))


if __name__ == "__main__":
    unittest.main()
