# 作者：vick
# 邮箱：ykun@yk9811.com

"""迭代化流程（verification-flow-rework）批次 1 的回归测试。

覆盖三组不变量：
1. 存量 state 迁移（schema v4→v5）：旧完成态不按同编号继承，历史证据保留、
   迁移可审计（flow_migration 审计段 + 事件日志）；
2. scoped digest：纯新增进阶/增强用例（case_iterations/、tc/it/）不退基线停点、
   不使 MV1/MV2 失效；共享生成视图（追溯矩阵、迭代 tc_list）不反向污染基线指纹；
3. 基线变更仍级联：改基础计划源（case_catalog_base.yaml）按依赖闭包退回并让
   MV1/MV2 进入需复核。
"""

import json
import os
import unittest

from framework.tests.util import RepoTest, make_handoff, write


CATALOG = """# demo 基础用例目录（基线）

| CASE-ID | 层级 | 激励方式 | 功能点 | 比对节点 | 种子策略 |
|---|---|---|---|---|---|
| CASE-DEMO-001 | basic | directed | VP-DEMO-001 | CHECK-DEMO-001 | 定值 |
"""


def _done_state(root, name, sids, with_fingerprints=True):
    """把 sids 的停点行置为完成并写上当前产物指纹（直接构造"已推完"现场）。"""
    from framework.engine.runtime import _product_digest
    from framework.flow import load
    from framework.state import state_path
    with open(state_path(root, name), encoding="utf-8") as fh:
        state = json.load(fh)
    model = load()
    from framework.state import stop_row
    for sid in sids:
        row = stop_row(state, sid)
        row["state"] = "完成（审核通过）"
        row["done_at"] = "2026-01-01 00:00:00"
        if with_fingerprints:
            row["fingerprint"] = _product_digest(root, name, model["by_id"][sid])
    with open(state_path(root, name), "w", encoding="utf-8") as fh:
        json.dump(state, fh, ensure_ascii=False, indent=2)
    return state


class MigrationV5Test(RepoTest):
    def test_v4_done_states_do_not_inherit_new_semantics(self):
        root = self.copy()
        from framework.flow import NOT_STARTED, DONE
        from framework.state import init_sys, load_state, state_path
        init_sys(root, "demo")
        # 构造一份 v4 存量：停点全 DONE、里程碑已确认、有运行/裁决/豁免证据，
        # 且没有 v5 的新键（iterations/seq.IT）。
        path = state_path(root, "demo")
        with open(path, encoding="utf-8") as fh:
            state = json.load(fh)
        state["schema"] = 4
        state.pop("iterations", None)
        state["seq"].pop("IT", None)
        for row in state["stops"]:
            row["state"] = DONE
            row["done_at"] = "2026-01-01 00:00:00"
            row["fingerprint"] = "legacy-digest"
        state["milestones"] = {"MV1": {"id": "MV1", "time": "2026-01-01 00:00:00",
                                       "fingerprints": {"1": "legacy"}}}
        state["runs"] = [{"id": "R001", "capability": "sim", "status": "pass"}]
        state["decisions"] = {"1": [{"id": "D0-001", "kind": "方向", "content": "初始方向",
                                     "pick": "A", "source": "I001",
                                     "time": "2026-01-01 00:00:00"}]}
        state["waivers"] = [{"rule": "COV", "where": "x", "decision": "D0-001"}]
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(state, fh, ensure_ascii=False, indent=2)
        migrated = load_state(root, "demo")
        # 事件暂存随下一次写命令落盘：做一次空写把"流程迁移"事件压进日志。
        # ① 旧 DONE 不按同编号继承：全部重置为未开始，里程碑确认清空。
        self.assertTrue(all(row["state"] == NOT_STARTED for row in migrated["stops"]))
        self.assertEqual(migrated["milestones"], {})
        # ② 历史证据保留：运行、裁决、豁免原样。
        self.assertEqual([r["id"] for r in migrated["runs"]], ["R001"])
        self.assertEqual(migrated["decisions"]["1"][0]["id"], "D0-001")
        self.assertEqual(migrated["waivers"][0]["decision"], "D0-001")
        # ③ 迭代段就位、迁移可审计。
        self.assertEqual(migrated["iterations"], [])
        self.assertIn("IT", migrated["seq"])
        audit = migrated["flow_migration"]
        self.assertEqual(audit["from_schema"], 4)
        self.assertEqual(audit["to_schema"], 5)
        self.assertEqual(audit["to_model_version"], 3)
        self.assertNotIn("from_model_version", audit)
        self.assertTrue(audit["reason"])
        self.assertEqual(audit["stops"]["1"]["state"], DONE)
        self.assertEqual(audit["milestones"]["MV1"]["id"], "MV1")
        # ③b position 重置为未开始口径（旧完成态不再指向任何停点）。
        self.assertEqual(migrated["position"]["where"], "未开始")
        self.assertEqual(migrated["position"]["fingerprint"], "")
        # ④ 事件日志留痕（事件随下一次写命令提交）。
        from framework.state import state_txn
        with state_txn(root, "demo", cmd="test_flush") as state:
            pass
        events = open(os.path.join(root, "demo", "events.jsonl"), encoding="utf-8").read()
        self.assertIn("流程迁移", events)
        self.assertIn("flow_migration", open(state_path(root, "demo"), encoding="utf-8").read())


class LockCopyIsolationTest(RepoTest):
    def test_live_lock_registry_does_not_leak_into_copy(self):
        # 回归反例：源仓库活动台账里已有授权（如主持者的在途派工锁）时，测试副本的
        # 锁台账必须从空表开始，并发/冲突断言不随现场状态漂移。
        # 活动台账由测试自己构造（locks.grant 写进合成源仓库），不依赖外部现场。
        import shutil
        import tempfile
        from unittest import mock
        src = tempfile.mkdtemp(prefix="uvm-verif-lock-src-")
        parent, dest = None, None
        try:
            os.makedirs(os.path.join(src, "framework"), exist_ok=True)
            os.makedirs(os.path.join(src, "toolchain"), exist_ok=True)
            from framework import locks
            locks.grant(src, "lead-live", "demo-task", ["framework/"])
            data, _ = locks.load(src)
            self.assertEqual(len(data["locks"]), 1, "前置：合成源仓库里要有活动授权")
            from framework.tests import util
            with mock.patch.object(util, "checkout_root", return_value=src):
                parent, dest = util.copy_repo()
            copied, _ = locks.load(dest)
            self.assertEqual(copied["locks"], [],
                             "活动台账被带进了测试副本，隔离失效")
        finally:
            shutil.rmtree(src, ignore_errors=True)
            if parent:
                shutil.rmtree(parent, ignore_errors=True)


class ScopedDigestTest(RepoTest):
    def setUp(self):
        super().setUp()
        self.root = self.copy()
        from framework.state import init_sys
        init_sys(self.root, "demo")
        make_handoff(self.root, "demo", dut="demo_dut")
        base = os.path.join(self.root, "demo")
        write(os.path.join(base, "vplan_doc", "demo_vplan.md"), "# vplan\n")
        write(os.path.join(base, "vplan_doc", "demo_vspec.md"), "# vspec\n")
        write(os.path.join(base, "vplan_doc", "demo_case_plan.md"), "# case plan\n")
        write(os.path.join(base, "vplan_doc", "demo_case_catalog_base.yaml"), CATALOG)
        write(os.path.join(base, "vplan_doc", "demo_trace_matrix.md"), "# trace\n")
        write(os.path.join(base, "testbench", "demo_dut", "tc", "demo_dut_tc_list.svh"),
              "CASE-DEMO-001\n")

    def _digest(self, sid):
        from framework.engine.runtime import _product_digest
        from framework.flow import load
        return _product_digest(self.root, "demo", load()["by_id"][sid])

    def test_pure_additive_iteration_does_not_stale_baseline(self):
        # 基线 = V1–V12 全部相关行：纯新增进阶用例不退任何基线停点
        # （显式覆盖 V11——它的输入曾含整个 testbench/，是"不退 V1–V12"的敏感点）。
        before = {sid: self._digest(sid) for sid in range(1, 13)}
        base = os.path.join(self.root, "demo")
        # 纯增量：进阶迭代目录 + 迭代用例（含迭代自己的 tc_list 生成物）。
        write(os.path.join(base, "case_iterations", "IT-001.yaml"),
              "id: IT-001\ntier: advanced\ncases: [CASE-DEMO-101]\n")
        write(os.path.join(base, "testbench", "demo_dut", "tc", "it",
                           "demo_dut_it_tc_list.svh"), "CASE-DEMO-101\n")
        write(os.path.join(base, "testbench", "demo_dut", "tc", "it",
                           "demo_it_test.sv"), "class demo_it_test; endclass\n")
        for sid, digest in before.items():
            self.assertEqual(self._digest(sid), digest,
                             "纯新增迭代用例改变了停点 %d 的基线指纹" % sid)

    def test_shared_generated_views_do_not_pollute_baseline(self):
        base = os.path.join(self.root, "demo")
        before = {sid: self._digest(sid) for sid in (3, 10, 12)}
        # 共享生成视图 1：追溯矩阵并入迭代用例行（生成物再渲染）。
        write(os.path.join(base, "vplan_doc", "demo_trace_matrix.md"),
              "# trace\n| VP-DEMO-001 | CASE-DEMO-101 |\n")
        # 共享生成视图 2：迭代 tc_list 挂在 tc/it/（编译清单可 include）。
        write(os.path.join(base, "testbench", "demo_dut", "tc", "it",
                           "demo_dut_it_tc_list.svh"), "CASE-DEMO-101\n")
        for sid, digest in before.items():
            self.assertEqual(self._digest(sid), digest,
                             "共享生成视图改动污染了停点 %d 的基线指纹" % sid)
        # 基线纪律仍在：基础 tc_list（tc/ 根，属基础用例集）改动必须退回 V10/V12。
        write(os.path.join(base, "testbench", "demo_dut", "tc", "demo_dut_tc_list.svh"),
              "CASE-DEMO-001\nCASE-DEMO-002\n")
        self.assertNotEqual(self._digest(10), before[10])
        self.assertNotEqual(self._digest(12), before[12])
        self.assertEqual(self._digest(3), before[3])

    def test_baseline_change_cascades_and_flags_milestones(self):
        from framework.engine import tick_report
        from framework.engine.milestones import milestone_valid
        from framework.flow import DONE, NOT_STARTED, RUNNING
        from framework.state import init_sys, state_read, stop_row
        _done_state(self.root, "demo", list(range(1, 13)))
        # 里程碑确认基线：MV1 覆盖 1–3，MV2 覆盖 4–12（指纹为当前产物）。
        with open(os.path.join(self.root, "demo", "state.json"), encoding="utf-8") as fh:
            state = json.load(fh)
        from framework.engine.runtime import _product_digest
        from framework.flow import load
        model = load()
        state["milestones"] = {
            "MV1": {"id": "MV1", "time": "2026-01-01 00:00:00",
                    "fingerprints": {str(s): _product_digest(self.root, "demo", model["by_id"][s])
                                     for s in (1, 2, 3)}},
            "MV2": {"id": "MV2", "time": "2026-01-01 00:00:00",
                    "fingerprints": {str(s): _product_digest(self.root, "demo", model["by_id"][s])
                                     for s in range(4, 13)}},
        }
        with open(os.path.join(self.root, "demo", "state.json"), "w", encoding="utf-8") as fh:
            json.dump(state, fh, ensure_ascii=False, indent=2)
        # 修改基础计划源（公共基线）：case_catalog_base.yaml 属 v3_baseline、
        # v10_basic_cases、v12_smoke_inputs 三个基线 scope。
        write(os.path.join(self.root, "demo", "vplan_doc", "demo_case_catalog_base.yaml"),
              CATALOG + "| CASE-DEMO-002 | basic | directed | VP-DEMO-001 | CHECK-DEMO-001 | 定值 |\n")
        tick_report(self.root, "demo")
        state = state_read(self.root, "demo")
        # 行 3 自身退回；其依赖闭包下游（4–12 已启动行）级联退回；行 1–2 不受影响。
        self.assertEqual(stop_row(state, 3)["state"], RUNNING)
        self.assertEqual(stop_row(state, 10)["state"], RUNNING)
        self.assertEqual(stop_row(state, 12)["state"], RUNNING)
        self.assertEqual(stop_row(state, 1)["state"], DONE)
        self.assertEqual(stop_row(state, 2)["state"], DONE)
        # 两个里程碑都进入需复核（指纹变化），不静默作数。
        self.assertFalse(milestone_valid(self.root, "demo", state, "MV1")["valid"])
        self.assertFalse(milestone_valid(self.root, "demo", state, "MV2")["valid"])




def _blocking(findings):
    return [item for item in findings if item.get("level") != "hint"]


class CaseTierGateTest(RepoTest):
    """基础用例目录与分层闸门（方案 §7/验收 1/2/3）。

    - V10 只要求基础用例实现，backlog（advanced/enhanced/directed）不阻断；
    - 冒烟集严格等于全部基础用例：漏跑/替代都记 SM5；
    - 新增 active 用例后旧全量不再算当前全量（case_set 摘要失效）。
    """
    def setUp(self):
        super().setUp()
        self.root = self.copy()
        from framework.state import init_sys
        init_sys(self.root, "demo")
        make_handoff(self.root, "demo", dut="demo_dut")
        base = os.path.join(self.root, "demo")
        self.tc_dir = os.path.join(base, "testbench", "demo_dut", "tc")
        write(os.path.join(base, "testbench", "demo_dut", "demo_dut_tb_pkg.sv"),
              "package demo_dut_tb_pkg; endclass\n")
        write(os.path.join(base, "vplan_doc", "demo_case_plan.md"),
              "# 用例规划\n\n| CASE-ID | 功能点 | 层级 |\n|---|---|---|\n"
              "| CASE-DEMO-001 | VP-DEMO-001 | basic |\n"
              "| CASE-DEMO-101 | VP-DEMO-001 | advanced |\n")

    def _catalog(self, rows):
        write(os.path.join(self.root, "demo", "vplan_doc", "demo_case_catalog_base.yaml"),
              "cases:\n" + "".join("- {case: %s, tier: %s}\n" % row for row in rows))

    def test_v10_backlog_cases_do_not_block(self):
        self._catalog([("CASE-DEMO-001", "basic"), ("CASE-DEMO-101", "advanced")])
        write(os.path.join(self.tc_dir, "demo_dut_tc_list.svh"), "CASE-DEMO-001\n")
        write(os.path.join(self.tc_dir, "demo_dut_test.sv"),
              "import uvm_pkg::*;\nclass demo_dut_test extends uvm_test;\n"
              "  `uvm_component_utils(demo_dut_test)\n  // CASE-DEMO-001\nendclass\n")
        from framework.flow import load
        from framework.gates.tc import scan
        findings = scan(self.root, "demo", load()["by_id"][10], {},
                        os.path.join(self.root, "demo"))
        self.assertFalse(_blocking(findings),
                         "backlog 用例（advanced）没有 test 不得阻断 V10：%s" % findings)
        # 基础用例缺 test/缺登记仍然阻断（TC1：规划的基础用例没有对应实现）。
        self._catalog([("CASE-DEMO-001", "basic"), ("CASE-DEMO-002", "basic")])
        write(os.path.join(self.tc_dir, "demo_dut_tc_list.svh"), "CASE-DEMO-001\n")
        findings = scan(self.root, "demo", load()["by_id"][10], {},
                        os.path.join(self.root, "demo"))
        self.assertTrue(any(f.get("rule") == "TC1" and "CASE-DEMO-002" in f.get("detail", "")
                            for f in findings), findings)

    def _smoke_scan(self):
        from framework.engine.runs import case_set_digest
        from framework.flow import load
        from framework.gates.smoke import scan
        write(os.path.join(self.root, "demo", "evidence", "demo_smoke_report.md"),
              "# 冒烟报告\n\n## 2. 基础用例集\n\n- 全部 basic CASE×seed\n")
        run = {"id": "R001", "capability": "sim", "status": "pass",
               "scope": {"scenario": "smoke",
                         "case_set": case_set_digest(self.root, "demo", include_it=False),
                         "seeds": ["1"]}}
        return scan(self.root, "demo", load()["by_id"][12], {"runs": [run]},
                    os.path.join(self.root, "demo"))

    def test_smoke_requires_every_basic_case(self):
        self._catalog([("CASE-DEMO-001", "basic"), ("CASE-DEMO-002", "basic")])
        write(os.path.join(self.tc_dir, "demo_dut_tc_list.svh"), "CASE-DEMO-001\n")
        hit = [f for f in self._smoke_scan() if f.get("rule") == "SM5"]
        self.assertTrue(any("CASE-DEMO-002" in f.get("detail", "") for f in hit),
                        "漏跑基础用例必须阻断冒烟：%s" % hit)
        # 额外用例不能替代基础集：非基础用例混进基础 tc_list 也违例。
        write(os.path.join(self.tc_dir, "demo_dut_tc_list.svh"),
              "CASE-DEMO-001\nCASE-DEMO-002\nCASE-DEMO-101\n")
        hit = [f for f in self._smoke_scan() if f.get("rule") == "SM5"]
        self.assertTrue(any("CASE-DEMO-101" in f.get("detail", "") for f in hit), hit)
        # 目录与 tc_list 对齐后通过。
        write(os.path.join(self.tc_dir, "demo_dut_tc_list.svh"),
              "CASE-DEMO-001\nCASE-DEMO-002\n")
        self.assertFalse([f for f in self._smoke_scan() if f.get("rule") == "SM5"])

    def test_new_active_case_invalidates_old_full_regression(self):
        from framework.engine.runs import case_set_digest, run_inputs_digest
        from framework.flow import load
        from framework.gates.sim import scan
        run = {"id": "R001", "capability": "sim", "status": "pass",
               "scope": {"scenario": "sys", "tc": "",
                         "case_set": case_set_digest(self.root, "demo"),
                         "iteration": "IT-001"},
               "checks": {"full_regression": 1}}
        run["inputs_digest"] = run_inputs_digest(self.root, "demo", run)
        state = {"runs": [run],
                 # 瓶颈判据已项目化配置 + 迭代已严格闭合（闭合验真在 close 时做）。
                 "thresholds": {"advanced_plateau_rounds": 1},
                 "iterations": [
            {"id": "IT-001", "tier": "advanced", "status": "closed",
             "cases": ["CASE-DEMO-101"], "regression": "R001", "coverage": "R002",
             "hits": [], "gaps": [], "closed_evidence": "bin 已归因补例"}]}
        self.assertFalse([f for f in _blocking(
            scan(self.root, "demo", load()["by_id"][13], state,
                 os.path.join(self.root, "demo")))])
        # 新增 active 用例后：旧全量不再是当前全量（case_set 失效 → REG3）。
        write(os.path.join(self.tc_dir, "it", "demo_it_test.sv"),
              "class demo_it_test; endclass\n")
        findings = scan(self.root, "demo", load()["by_id"][13], state,
                        os.path.join(self.root, "demo"))
        self.assertTrue(any("不再算当前全量" in f.get("detail", "") for f in findings),
                        findings)


class CoverageModeGateTest(RepoTest):
    """中间收集与最终准出分离（方案 §9.3/验收 6/7）。

    collect 模式不查阈值（中间迭代允许覆盖率低于最终阈值）；final 模式加阈值
    与 final 绑定判据（CC5）。
    """
    def _cov_scan(self, mode):
        from framework.engine.runs import run_inputs_digest
        from framework.flow import load
        from framework.gates.coverage_gate import scan
        sim = {"id": "R001", "capability": "sim", "status": "pass",
               "scope": {"scenario": "sys", "tc": ""}}
        sim["inputs_digest"] = run_inputs_digest(self.root, "demo", sim)
        cov = {"id": "R002", "capability": "coverage", "status": "pass",
               "scope": {"based_on_sim": "R001"}, "checks": {"func": "60"}}
        cov["inputs_digest"] = run_inputs_digest(self.root, "demo", cov)
        write(os.path.join(self.root, "demo", "evidence", "demo_cov_report.md"),
              "# 覆盖率报告\n\n## 2. 数据来源与合并\n\n- R001\n\n"
              "## 5. 未覆盖归因\n\n- 剩余 bin 已归因\n")
        stop = {"id": 14, "coverage_mode": mode}
        return scan(self.root, "demo", stop, {"runs": [sim, cov]},
                    os.path.join(self.root, "demo"))

    def setUp(self):
        super().setUp()
        self.root = self.copy()
        from framework.state import init_sys
        init_sys(self.root, "demo")
        make_handoff(self.root, "demo", dut="demo_dut")

    def test_collect_mode_accepts_below_threshold(self):
        findings = self._cov_scan("collect")
        self.assertFalse([f for f in findings if f.get("rule") in ("CC2", "CC1", "COV")],
                         "中间收集不得按最终阈值判：%s" % findings)

    def test_final_mode_requires_final_run_and_thresholds(self):
        findings = self._cov_scan("final")
        self.assertTrue(any(f.get("rule") == "CC5" and "final" in f.get("detail", "")
                            for f in findings), findings)
        # func=60 低于最终阈值 100：CC2 判低于阈值（最终准出判据）。
        self.assertTrue(any(f.get("rule") == "CC2" and "func=60" in f.get("detail", "")
                            for f in findings), findings)


class IterationLedgerTest(RepoTest):
    """迭代台账与签核约束（方案 §9.1/§11.3/验收 8/9）。"""
    def test_open_record_close_flow(self):
        root = self.copy()
        from framework.engine import iterations
        from framework.engine.iterations import EngineError
        from framework.state import state_read
        from framework.state import init_sys
        init_sys(root, "demo")
        it = iterations.iteration_open(root, "demo", "advanced", "覆盖洞",
                                       ["CASE-DEMO-101"])
        self.assertEqual(it, "IT-001")
        # 未登记回归就闭合：拒绝。
        with self.assertRaises(EngineError):
            iterations.iteration_close(root, "demo", it, "证据")
        # 伪 R 号闭合：拒绝（闭合验真：R 号必须存在、pass、全量、绑定本迭代）。
        iterations.iteration_record(root, "demo", it, regression="R999",
                                    gaps=["VP-DEMO-001 交叉 bin 未命中"])
        with self.assertRaises(EngineError):
            iterations.iteration_close(root, "demo", it, "伪证据")
        # 构造真实证据：全量回归 R001（绑定本迭代 + 当前 case_set）与覆盖率 R002
        #（based_on_sim=R001）。
        from framework.engine.runs import case_set_digest
        from framework.state import state_txn
        case_set = case_set_digest(root, "demo")
        with state_txn(root, "demo", cmd="test_seed_runs") as state:
            state["seq"]["R"] = 2
            state["runs"] = [
                {"id": "R001", "capability": "sim", "status": "pass",
                 "scope": {"scenario": "sys", "tc": "", "iteration": "IT-001",
                           "case_set": case_set},
                 "checks": {"full_regression": 1}},
                {"id": "R002", "capability": "coverage", "status": "pass",
                 "scope": {"based_on_sim": "R001", "case_set": case_set}},
            ]
        iterations.iteration_record(root, "demo", it, regression="R001",
                                    coverage="R002")
        # tick 清单在开放迭代时给出下一步（迭代 reconcile，方案 §11.2）。
        from framework.engine.tick import _tick_lists
        todo, _ = _tick_lists(root, "demo", state_read(root, "demo"))
        self.assertTrue(any("迭代 IT-001" in str(entry) for entry in todo), todo)
        iterations.iteration_close(root, "demo", it, "交叉 bin 已补例归因")
        state = state_read(root, "demo")
        self.assertEqual(iterations.open_iterations(state), [])
        row = (state.get("iterations") or [])[0]
        self.assertEqual(row["status"], "closed")
        self.assertEqual(row["regression"], "R001")
        # 闭合后的审计证据不可改写：拒绝新 R 号、命中与覆盖洞追加，原记录保持不变。
        with self.assertRaises(EngineError):
            iterations.iteration_record(root, "demo", it, regression="R003", hits=["cg.late"])
        unchanged = state_read(root, "demo")["iterations"][0]
        self.assertEqual(unchanged["regression"], "R001")
        self.assertEqual(unchanged["coverage"], "R002")
        self.assertNotIn("cg.late", unchanged["hits"])

    def test_signoff_rejects_open_iterations(self):
        root = self.copy()
        from framework.engine import iterations
        from framework.gates.signoff import scan as signoff_scan
        from framework.flow import load
        from framework.state import init_sys, sys_dir
        from framework.state import init_sys as _init
        _init(root, "demo")
        iterations.iteration_open(root, "demo", "enhanced", "覆盖洞", ["CASE-DEMO-201"])
        from framework.state import state_read
        state = state_read(root, "demo")
        findings = signoff_scan(root, "demo", load()["by_id"][16], state, sys_dir(root, "demo"))
        self.assertTrue(any(f.get("rule") == "SIGN3" and "开放迭代" in f.get("detail", "")
                            for f in findings), findings)


class ConstraintFrontLoadGateTest(RepoTest):
    """约束与清单前移（方案 §6.2/验收 11）：VPLAN 约束清单 + V5 双向对账。"""
    def setUp(self):
        super().setUp()
        self.root = self.copy()
        from framework.state import init_sys
        init_sys(self.root, "demo")
        make_handoff(self.root, "demo", dut="demo_dut")

    def _vplan_scan(self, state=None):
        from framework.flow import load
        from framework.gates.vplan import scan
        return scan(self.root, "demo", load()["by_id"][2], state or {},
                    os.path.join(self.root, "demo"))

    def test_vplan_requires_constraint_lists_with_common_rids(self):
        base = os.path.join(self.root, "demo")
        write(os.path.join(base, "vplan_doc", "demo_vplan.md"),
              "# vplan\n\n范围外：无。\n")
        findings = self._vplan_scan()
        self.assertTrue(any(f.get("rule") == "VP6" for f in findings), findings)
        self.assertTrue(any(f.get("rule") == "VP7" for f in findings), findings)
        self.assertTrue(any(f.get("rule") == "VR7" for f in findings), findings)
        # AC 表缺 R-ID 列也拦（公共约束 ID 必须在 VPLAN 定义）。
        write(os.path.join(base, "vplan_doc", "demo_vplan.md"),
              "# vplan\n\n| AC-ID | 参数 |\n|---|---|\n| AC-DEMO-001 | width |\n\n"
              "无硬件约束。\n")
        findings = self._vplan_scan()
        self.assertTrue(any(f.get("rule") == "VP6" and "R-ID" in f.get("detail", "")
                            for f in findings), findings)
        # 齐 AC/HC（含 R-ID）+ 确认记录后通过。
        state = {"decisions": {"1": [
            {"id": "D1-001", "kind": "方向", "content": "随机约束确认",
             "pick": "确认", "source": "I001", "time": "2026-01-01 00:00:00"}]}}
        write(os.path.join(base, "vplan_doc", "demo_vplan.md"),
              "# vplan\n\n| AC-ID | R-ID | 参数 |\n|---|---|---|\n"
              "| AC-DEMO-001 | R001 | width |\n\n| HC-ID | 前置条件 |\n|---|---|\n"
              "| HC-DEMO-001 | 复位后 |\n")
        self.assertFalse([f for f in self._vplan_scan(state)
                          if f.get("rule") in ("VP6", "VP7", "VR7")],
                         self._vplan_scan(state))

    def test_rand_gate_reconciles_with_vplan(self):
        from framework.flow import load
        from framework.gates.rand import scan as rand_scan
        base = os.path.join(self.root, "demo")
        write(os.path.join(base, "vplan_doc", "demo_vplan.md"),
              "# vplan\n\n| AC-ID | R-ID |\n|---|---|\n| AC-DEMO-001 | R001 |\n")
        write(os.path.join(base, "vplan_doc", "demo_rand_spec.md"),
              "# rand spec\n\n| R-ID | 代码符号 |\n|---|---|\n"
              "| R001 | width |\n| R009 | mode |\n")
        findings = rand_scan(self.root, "demo", load()["by_id"][5], {}, base)
        self.assertTrue(any(f.get("rule") == "VR2" and "R009" in f.get("detail", "")
                            for f in findings),
                        "代码自造的公共约束必须被对账拦下：%s" % findings)




class JudgeCollectModeTest(RepoTest):
    """运行层：中间收集与最终准出分离（修正项 3）。

    judge 缺省 scope 保持旧口径；显式非 final collect 低覆盖也 pass；final 才比阈值。
    """
    def test_low_coverage_collect_pass_final_fail(self):
        from framework.profile_run import judge
        checks = {"line": 40, "cond": 30, "fsm": 20, "tgl": 10, "func": 50}
        self.assertEqual(judge("coverage", checks, profile={}), "fail",
                         "缺省 scope 保持旧口径（按最终阈值判）")
        self.assertEqual(judge("coverage", checks, profile={}, scope={"final": False}), "pass",
                         "中间收集允许低于最终阈值")
        self.assertEqual(judge("coverage", checks, profile={}, scope={"final": True}), "fail")
        # collect 仍拦非法阈值下调（COV 无豁免）与缺指标/脏值。
        import os
        from framework.tests.util import write as _write
        root = self.copy()
        # cov_gate.txt 语法是 key=value（见 framework/coverage.py gate_overrides）。
        _write(os.path.join(root, "demo", "testbench", "cov_gate.txt"), "line=30\n")
        self.assertEqual(judge("coverage", checks, profile={}, sys_root=os.path.join(root, "demo"),
                              scope={"final": False}), "fail",
                         "cov_gate.txt 下调且无豁免在 collect 也拦")
        self.assertEqual(judge("coverage", {"func": "x"}, profile={}, scope={"final": False}), "error")


class VspecClosureTest(RepoTest):
    """V3 规格闭合不含实现代码；V7 核 CFG/FLOW 锚点；V8 核 CHECK 落点（修正项 2）。"""
    VPLAN = ("# vplan\n\n| VP-ID | 功能点 | 来源 | 模块 | 风险 | 验证引擎 | 通过准则 | 覆盖 bin |\n"
             "|---|---|---|---|---|---|---|---|\n"
             "| VP-DEMO-001 | 复位 | A001 | demo_dut | 低 | scb | scb | cg |\n\n"
             "| HC-ID | 前置条件 |\n|---|---|\n| HC-DEMO-001 | 复位后 |\n")
    VSPEC = ("# vspec\n\n| CFG-ID | 关联 HC-ID | 步骤 |\n|---|---|---|\n"
             "| CFG-DEMO-001 | HC-DEMO-001 | 写寄存器 |\n\n"
             "| FLOW-ID | 状态 | 事件顺序 |\n|---|---|---|\n"
             "| FLOW-DEMO-001 | busy | CFG-DEMO-001 |\n\n"
             "| CHECK-ID | 功能点 | 期望来源 |\n|---|---|---|\n"
             "| CHECK-DEMO-001 | VP-DEMO-001 | scb |\n")
    def setUp(self):
        super().setUp()
        self.root = self.copy()
        from framework.state import init_sys
        init_sys(self.root, "demo")
        make_handoff(self.root, "demo", dut="demo_dut")
        base = os.path.join(self.root, "demo")
        write(os.path.join(base, "vplan_doc", "demo_vplan.md"), self.VPLAN)
        write(os.path.join(base, "vplan_doc", "demo_vspec.md"), self.VSPEC)
        self.vs = os.path.join(base, "vplan_doc", "demo_vspec.md")

    def _vspec_scan(self):
        from framework.flow import load
        from framework.gates.vspec import scan
        return scan(self.root, "demo", load()["by_id"][3], {}, os.path.join(self.root, "demo"))

    def test_v3_spec_closure_without_implementation_code(self):
        # 规格闭合通过：不要求 CHECK/CFG 在平台代码出现（无实现代码不影响 V3）。
        self.assertEqual([f for f in self._vspec_scan() if f.get("rule") == "VS2"], [])
        # 引用闭合反例：CFG 引用不存在的 HC、case 引用未登记 CHECK。
        write(self.vs, self.VSPEC.replace("HC-DEMO-001", "HC-DEMO-999"))
        self.assertTrue(any(f.get("rule") == "VS3" and "HC-DEMO-999" in f.get("detail", "")
                            for f in self._vspec_scan()), self._vspec_scan())
        write(os.path.join(self.root, "demo", "vplan_doc", "demo_case_plan.md"),
              "# 用例\n\n| CASE-ID | 功能点 | 比对节点 |\n|---|---|---|\n"
              "| CASE-DEMO-001 | VP-DEMO-001 | CHECK-DEMO-777 |\n")
        self.assertTrue(any(f.get("rule") == "VS3" and "CHECK-DEMO-777" in f.get("detail", "")
                            for f in self._vspec_scan()), self._vspec_scan())

    def test_v7_requires_cfg_flow_anchors(self):
        from framework.flow import load
        from framework.gates.vspec import scan
        findings = scan(self.root, "demo", load()["by_id"][7], {}, os.path.join(self.root, "demo"))
        self.assertTrue(any(f.get("rule") == "VS4" and "CFG-DEMO-001" in f.get("detail", "")
                            for f in findings),
                        "V7 缺 CFG/FLOW 实现锚点必须阻断：%s" % findings)

    def test_v8_requires_check_landing(self):
        # refm 闸门要先看到平台（CHECK 落点核对在平台循环里）。
        write(os.path.join(self.root, "demo", "testbench", "demo_dut", "demo_dut_tb_pkg.sv"),
              "package demo_dut_tb_pkg; endpackage\n")
        from framework.flow import load
        from framework.gates.refm import scan as refm_scan
        findings = refm_scan(self.root, "demo", load()["by_id"][8], {}, os.path.join(self.root, "demo"))
        self.assertTrue(any(f.get("rule") == "VG8" and "CHECK-DEMO-001" in f.get("detail", "")
                            for f in findings),
                        "V8 缺 CHECK 落点必须阻断：%s" % findings)


class CaseCountSumTest(RepoTest):
    """修正项 5：active 计数按目录累计（不是 max）；基础实现不含 tc/it。"""
    def test_case_count_sums_basic_and_it(self):
        root = self.copy()
        from framework.state import init_sys
        from framework.gates.tc import case_count
        init_sys(root, "demo")
        tc = os.path.join(root, "demo", "testbench", "demo_dut", "tc")
        write(os.path.join(tc, "demo_dut_tc_list.svh"), "CASE-DEMO-001\nCASE-DEMO-002\nCASE-DEMO-003\n")
        write(os.path.join(tc, "it", "demo_dut_it_tc_list.svh"), "CASE-DEMO-101\nCASE-DEMO-102\n")
        self.assertEqual(case_count(os.path.join(root, "demo"), "demo_dut"), 3)
        self.assertEqual(case_count(os.path.join(root, "demo"), "demo_dut", include_it=True), 5)


class CaseSetMetadataTest(RepoTest):
    """修正项 6：只改 YAML 元数据也使旧运行证据失效。"""
    def test_catalog_only_change_invalidates_run(self):
        from framework.engine.runs import case_set_digest
        root = self.copy()
        from framework.state import init_sys
        init_sys(root, "demo")
        write(os.path.join(root, "demo", "testbench", "demo_dut", "tc", "t.sv"), "class t; endclass\n")
        write(os.path.join(root, "demo", "vplan_doc", "demo_case_catalog_base.yaml"),
              "cases:\n- {case: CASE-DEMO-001, tier: basic, seed: 1}\n")
        before = case_set_digest(root, "demo")
        write(os.path.join(root, "demo", "vplan_doc", "demo_case_catalog_base.yaml"),
              "cases:\n- {case: CASE-DEMO-001, tier: basic, seed: 8}\n")
        self.assertNotEqual(before, case_set_digest(root, "demo"),
                            "只改参数矩阵/约束元数据也必须使旧 run 失效")


class TraceEvidenceClosureTest(RepoTest):
    """修正项 9：有用例但未跑/未覆盖不能闭合（前期允许进行中）。"""
    def test_cases_without_run_evidence_stay_in_progress(self):
        root = self.copy()
        from framework.state import init_sys
        from framework.trace import TraceMatrix
        init_sys(root, "demo")
        write(os.path.join(root, "demo", "vplan_doc", "demo_vplan.md"),
              "# vplan\n\n## 2. 功能点清单\n\n"
              "| VP-ID | 功能点 | 来源 | 模块 | 风险 | 验证引擎 | 通过准则 | 覆盖 bin |\n"
              "|---|---|---|---|---|---|---|---|\n"
              "| VP-DEMO-001 | 复位 | A001 | demo_dut | 低 | scb | scb | cg |\n")
        write(os.path.join(root, "demo", "vplan_doc", "demo_case_plan.md"),
              "# 用例\n\n## 2. 用例规划\n\n| CASE-ID | 功能点 |\n|---|---|\n| CASE-DEMO-001 | VP-DEMO-001 |\n")
        rows = TraceMatrix(os.path.join(root, "demo"), {}).rows()
        self.assertEqual(rows[0]["status"], "进行中",
                         "有用例但没有运行证据不得判闭合：%s" % rows[0])


class PlateauGateTest(RepoTest):
    """修正项 10：V13 瓶颈判据项目化配置，未配置不选默认值。"""
    def setUp(self):
        super().setUp()
        self.root = self.copy()
        from framework.state import init_sys
        init_sys(self.root, "demo")
        make_handoff(self.root, "demo", dut="demo_dut")
        write(os.path.join(self.root, "demo", "testbench", "demo_dut", "tc", "t.sv"),
              "class t; endclass\n")

    def _scan(self, state):
        from framework.flow import load
        from framework.gates.sim import scan
        return scan(self.root, "demo", load()["by_id"][13], state,
                    os.path.join(self.root, "demo"))

    def test_unconfigured_plateau_blocks_with_decision_reason(self):
        run = {"id": "R001", "capability": "sim", "status": "pass",
               "scope": {"scenario": "sys", "tc": "", "iteration": "IT-001",
                         "case_set": "x"}, "checks": {"full_regression": 1}}
        findings = self._scan({"runs": [run], "iterations": []})
        self.assertTrue(any("advanced_plateau_rounds" in f.get("detail", "")
                            and "裁决" in f.get("detail", "") for f in findings),
                        "未配置瓶颈判据必须点名项目裁决：%s" % findings)

    def test_plateau_requires_closed_advanced_without_open_iterations(self):
        from framework.engine.runs import case_set_digest
        cs = case_set_digest(self.root, "demo")
        run = {"id": "R001", "capability": "sim", "status": "pass",
               "scope": {"scenario": "sys", "tc": "", "iteration": "IT-001",
                         "case_set": cs}, "checks": {"full_regression": 1}}
        state = {"runs": [run], "thresholds": {"advanced_plateau_rounds": 1},
                 "iterations": [
                     {"id": "IT-001", "tier": "advanced", "status": "open",
                      "cases": [], "regression": "R001", "hits": []},
                     {"id": "IT-002", "tier": "enhanced", "status": "open",
                      "cases": [], "regression": "R001", "hits": []}]}
        findings = self._scan(state)
        self.assertTrue(any("开放迭代" in f.get("detail", "") for f in findings), findings)
        # 两轮严格闭合且 hits 为空：不再有瓶颈违例。
        state["iterations"] = [
            {"id": "IT-001", "tier": "advanced", "status": "closed", "cases": [],
             "regression": "R001", "coverage": "R002", "hits": [],
             "closed_evidence": "归因完成"},
            {"id": "IT-002", "tier": "advanced", "status": "closed", "cases": [],
             "regression": "R003", "coverage": "R004", "hits": [],
             "closed_evidence": "归因完成"}]
        self.assertFalse([f for f in self._scan(state) if "瓶颈" in f.get("detail", "")],
                         self._scan(state))


class PerBinSignoffTest(RepoTest):
    """修正项 11：最终准出逐 bin 核对，func=100 不能绕过。"""
    def setUp(self):
        super().setUp()
        self.root = self.copy()
        from framework.state import init_sys
        init_sys(self.root, "demo")

    def test_final_requires_bin_hits(self):
        from framework.engine.runs import run_inputs_digest
        from framework.flow import load
        from framework.gates.coverage_gate import scan
        write(os.path.join(self.root, "demo", "cov_doc", "cov_map.yaml"),
              "features:\n- cov_id: COV-F-001\n  feature: VP-DEMO-001\n  bins: [cg.a]\n")
        sim = {"id": "R001", "capability": "sim", "status": "pass",
               "scope": {"scenario": "sys", "tc": "", "final": True},
               "checks": {"full_regression": 1}}
        sim["inputs_digest"] = run_inputs_digest(self.root, "demo", sim)
        cov = {"id": "R002", "capability": "coverage", "status": "pass",
               "scope": {"final": True, "based_on_sim": "R001",
                         "case_set": "x"}, "checks": {"func": 100}}
        cov["inputs_digest"] = run_inputs_digest(self.root, "demo", cov)
        write(os.path.join(self.root, "demo", "evidence", "demo_cov_report.md"),
              "# 报告\n\n未覆盖归因：无。\n")
        findings = scan(self.root, "demo", load()["by_id"][14],
                        {"runs": [sim, cov]}, os.path.join(self.root, "demo"))
        self.assertTrue(any(f.get("rule") == "CC6" for f in findings),
                        "缺 bin_hits 不能用 func=100 绕过：%s" % findings)

    def test_final_valid_bin_hits_pass_without_name_error(self):
        """合法逐 bin 证据必须走完整 final 分支，不能在豁免集合处崩溃。"""
        from framework.engine.runs import case_set_digest, run_inputs_digest
        from framework.flow import load
        from framework.gates.coverage_gate import scan
        write(os.path.join(self.root, "demo", "testbench", "demo_dut", "tc",
                           "demo_dut_tc_list.svh"), "CASE-DEMO-001\n")
        write(os.path.join(self.root, "demo", "cov_doc", "cov_map.yaml"),
              "features:\n- cov_id: COV-F-001\n  feature: VP-DEMO-001\n  bins: [cg.a]\n")
        current = case_set_digest(self.root, "demo")
        sim = {"id": "R001", "capability": "sim", "status": "pass",
               "scope": {"scenario": "sys", "tc": "", "final": True,
                          "case_set": current},
               "checks": {"full_regression": 1}}
        sim["inputs_digest"] = run_inputs_digest(self.root, "demo", sim)
        cov = {"id": "R002", "capability": "coverage", "status": "pass",
               "scope": {"final": True, "based_on_sim": "R001", "case_set": current},
               "checks": {"line": 100, "cond": 100, "fsm": 100, "tgl": 100,
                           "func": 100, "bin_hits": {"cg.a": 2}}}
        cov["inputs_digest"] = run_inputs_digest(self.root, "demo", cov)
        write(os.path.join(self.root, "demo", "evidence", "demo_cov_report.md"),
              "# 报告\n\n未覆盖归因：无。\n")
        state = {"runs": [sim, cov], "decisions": {}, "waivers": [], "iterations": []}
        findings = scan(self.root, "demo", load()["by_id"][14], state,
                        os.path.join(self.root, "demo"))
        self.assertEqual(findings, [])


class MigrationStackTest(RepoTest):
    """修正项 14：v1→v5 叠加迁移（不只测 v4→v5）。"""
    def test_v1_state_migrates_through_all_steps(self):
        root = self.copy()
        from framework.flow import DONE, NOT_STARTED
        from framework.state import init_sys, load_state, state_path
        init_sys(root, "demo")
        path = state_path(root, "demo")
        with open(path, encoding="utf-8") as fh:
            state = json.load(fh)
        # 构造 v1 存量：旧状态名、human/completed_once、loop_side、无 seq.event。
        state["schema"] = 1
        for row in state["stops"]:
            row["state"] = "待人工审核"
            row["human"] = "主持者"
            row["completed_once"] = True
        state["loop_side"] = "rtl"
        state["seq"].pop("event", None)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(state, fh, ensure_ascii=False, indent=2)
        migrated = load_state(root, "demo")
        self.assertEqual(migrated["schema"], 5)
        # v1→v5 叠加后同样不继承完成态（旧状态名归一后按 v5 迁移重置）。
        self.assertTrue(all(row["state"] == NOT_STARTED for row in migrated["stops"]))
        # v1 遗留：待人工审核 → 已送审 → v5 重置；loop_side 转调试事项。
        self.assertTrue(any("由旧回路侧" in (item.get("text") or "")
                            for item in migrated.get("items") or []))
        self.assertIn("IT", migrated["seq"])
        self.assertEqual(migrated["flow_migration"]["from_schema"], 4)


if __name__ == "__main__":
    unittest.main()


class V3BasicOnlyTest(RepoTest):
    """修正项 1 反例：只有 basic 可过 V3，缺 enhanced 不挡；final 缺仍挡。"""
    VPLAN = ("# vplan\n\n| VP-ID | 功能点 | 来源 | 模块 | 风险 | 验证引擎 | 通过准则 | 覆盖 bin |\n"
             "|---|---|---|---|---|---|---|---|\n"
             "| VP-DEMO-001 | 复位 | A001 | demo_dut | 高 | scb | scb | cg |\n"
             "| VP-DEMO-002 | 饱和 | A001 | demo_dut | 低 | scb | scb | cg |\n")
    PLAN = ("# 用例规划\n\n| CASE-ID | 功能点 | 层级 |\n|---|---|---|\n"
            "| CASE-DEMO-001 | VP-DEMO-001 | basic |\n"
            "| CASE-DEMO-002 | VP-DEMO-002 | basic |\n")
    def _scans(self):
        from framework.flow import load
        from framework.gates.vplan import scan, final_case_findings
        base = os.path.join(self.root, "demo")
        v3 = scan(self.root, "demo", load()["by_id"][3], {}, base)
        final = final_case_findings(base, "demo", {})
        return v3, final

    def setUp(self):
        super().setUp()
        self.root = self.copy()
        from framework.state import init_sys
        init_sys(self.root, "demo")
        make_handoff(self.root, "demo", dut="demo_dut")
        write(os.path.join(self.root, "demo", "vplan_doc", "demo_vplan.md"), self.VPLAN)
        write(os.path.join(self.root, "demo", "vplan_doc", "demo_case_plan.md"), self.PLAN)

    def test_v3_passes_with_basic_only_final_still_blocks(self):
        v3, final = self._scans()
        # V3：只有 basic（缺 enhanced/压力视角）不阻断——VC1/VC6 都是最终判据。
        self.assertEqual([f for f in v3 if f.get("rule") in ("VC1", "VC6")], [],
                         "只有 basic 用例不得被 V3 阻断：%s" % v3)
        # final：高风险 VP-DEMO-001 缺压力/长随机视角仍挡（VC6）。
        self.assertTrue(any(f.get("rule") == "VC6" and "VP-DEMO-001" in f.get("detail", "")
                            for f in final), final)
        # backlog 登记后（case_iterations 带功能点）final VC1 仍按全量口径核对。
        write(os.path.join(self.root, "demo", "case_iterations", "IT-001.yaml"),
              "id: IT-001\ntier: advanced\ncases:\n- {case: CASE-DEMO-101, point: VP-DEMO-002}\n")
        _v3, final = self._scans()
        self.assertEqual([f for f in final if f.get("rule") == "VC1"], [], final)


class VerifyStateIterationTest(RepoTest):
    """修正项 8：verify_state 校验 IT 唯一性/层级/状态/R 引用形状。"""
    def test_verify_state_rejects_bad_iterations(self):
        root = self.copy()
        from framework.state import init_sys, state_path, verify_state
        init_sys(root, "demo")
        path = state_path(root, "demo")
        def write_state(its):
            with open(path, encoding="utf-8") as fh:
                state = json.load(fh)
            state["iterations"] = its
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(state, fh, ensure_ascii=False, indent=2)
            return verify_state(root, "demo")
        ok, _ = write_state([{"id": "IT-001", "tier": "advanced", "status": "open",
                              "regression": "R001", "cases": []}])
        self.assertTrue(ok)
        ok, msg = write_state([{"id": "IT-001", "tier": "advanced", "status": "open", "cases": []},
                               {"id": "IT-001", "tier": "enhanced", "status": "open", "cases": []}])
        self.assertFalse(ok)
        self.assertIn("重复", msg)
        ok, msg = write_state([{"id": "IT-001", "tier": "basic", "status": "open", "cases": []}])
        self.assertFalse(ok)
        self.assertIn("层级", msg)
        ok, msg = write_state([{"id": "IT-001", "tier": "advanced", "status": "open",
                                "regression": "X1", "cases": []}])
        self.assertFalse(ok)
        self.assertIn("R 号", msg)


class HandoffExportKindsTest(RepoTest):
    """修正项 12：导出算法/寄存器/接口显式输入为独立 kind，闸门识别。"""
    def test_export_semantic_kinds_satisfy_input_groups(self):
        import subprocess
        import sys as _sys
        root = self.copy()
        dev = os.path.join(root, "dev", "demo_sys")
        write(os.path.join(dev, "spec_doc", "demo_sys_spec.md"),
              "# spec\n\n| 名字 | 方向 | 位宽 | 时钟域 | 说明 |\n|---|---|---|---|---|\n"
              "| clk | input | 1 | clk | 时钟 |\n")
        write(os.path.join(dev, "info_input", "overview.md"),
              "# 信息\n\n| 编号 | 文件 | 要点 | 可信度 |\n|---|---|---|---|\n| A001 | spec | 功能 | 强约束 |\n")
        write(os.path.join(dev, "flow_doc", "flow.md"), "# 流程\n")
        write(os.path.join(dev, "plan_doc", "plan.md"), "# 方案\n")
        write(os.path.join(dev, "algorithm_doc", "algo.md"), "# 算法\n")
        write(os.path.join(dev, "regs.md"), "# 寄存器\n")
        write(os.path.join(dev, "if.md"), "# 接口\n")
        proc = subprocess.run([
            _sys.executable, "tools/handoff_export.py",
            "--dev-root", dev, "--level", "plan", "--out", os.path.join(root, "dev_out"),
            "--algorithm", "algorithm_doc", "--register", "regs.md", "--interface", "if.md"],
            cwd=root, env=dict(os.environ, ADF_ROOT=root), capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        import yaml
        pkg = next(os.path.join(root, "dev_out", name)
                   for name in sorted(os.listdir(os.path.join(root, "dev_out"))))
        with open(os.path.join(pkg, "MANIFEST.yaml"), encoding="utf-8") as fh:
            manifest = yaml.safe_load(fh)
        kinds = [item["kind"] for item in manifest["items"]]
        for kind in ("algorithm", "register", "interface"):
            self.assertIn(kind, kinds, kinds)
        # 闸门侧：三类齐备时 HD3 不再要求 known_gaps 登记。
        from framework.gates.handoff import _input_group_findings
        self.assertEqual(_input_group_findings(manifest, "MANIFEST.yaml", pkg), [])
        # 缺 algorithm 且未登记 → HD3。
        manifest["items"] = [i for i in manifest["items"] if i["kind"] != "algorithm"]
        hit = _input_group_findings(manifest, "MANIFEST.yaml", pkg)
        self.assertTrue(any("算法文档" in f.get("detail", "") for f in hit), hit)


if __name__ == "__main__":
    unittest.main()
