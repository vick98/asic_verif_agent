# 作者：vick
# 邮箱：ykun@yk9811.com

"""本轮流程衔接与文档控制改进的反例回归。"""

import json
import os
import time
import unittest

from framework.tests.util import RepoTest, doc, make_handoff, review_report, write


VPLAN = doc("demo 验证计划", [
    ("验证范围与不验证范围", "验证 demo_dut 的复位功能。"),
    ("功能点清单",
     "| VP-ID | 功能点 | 来源 | 模块 | 风险 | 验证引擎 | 通过准则 | 覆盖 bin |\n"
     "|---|---|---|---|---|---|---|---|\n"
     "| VP-DEMO-001 | 复位释放 | A001 | demo_dut | 高 | scb | scb 比对 | cg_demo.basic |"),
    ("风险与验证引擎", "复位风险由 scoreboard 检查。"),
    ("输入追溯", "VP-DEMO-001 ← A001。"),
])

CASE_PLAN = doc("demo 用例规划", [
    ("用例编号规则", "CASE-DEMO-NNN。"),
    ("用例规划",
     "| CASE-ID | 功能点 | 场景 | 类型 | 配置 | 约束 ID | 判据 | 覆盖 bin | 优先级 | 种子策略 | 状态 |\n"
     "|---|---|---|---|---|---|---|---|---|---|---|\n"
     "| CASE-DEMO-001 | VP-DEMO-001 | 复位 | directed | default | — | scb | cg_demo.basic | P0 | seed=1 | 未开始 |"),
    ("边界与异常", "复位边界由 CASE-DEMO-001 覆盖。"),
    ("追溯矩阵", "见生成的追溯矩阵。"),
])


class ReviewImprovementTest(RepoTest):
    def instance(self, handoff=False):
        root = self.copy()
        from framework.state import init_sys
        init_sys(root, "demo")
        if handoff:
            make_handoff(root, "demo")
        return root

    def test_v10_digest_covers_real_dut_path(self):
        root = self.instance(handoff=True)
        from framework.engine.runtime import _product_digest
        from framework.flow import load
        path = os.path.join(root, "demo", "testbench", "demo_dut", "tc", "demo_test.sv")
        write(path, "class demo_test; endclass\n")
        before = _product_digest(root, "demo", load()["by_id"][10])
        write(path, "class demo_test; int changed; endclass\n")
        after = _product_digest(root, "demo", load()["by_id"][10])
        self.assertNotEqual(before, after)

    def test_historical_handoff_does_not_change_current_digest(self):
        root = self.instance(handoff=True)
        from framework.engine.runtime import _product_digest
        from framework.engine.runs import inputs_digest
        from framework.flow import load
        stop = load()["by_id"][12]
        before = _product_digest(root, "demo", stop)
        run_before = inputs_digest(root, "demo", capability="sim")
        write(os.path.join(root, "demo", "input", "handoff", "H-old", "docs", "old.md"),
              "历史包，不属于当前声明\n")
        self.assertEqual(before, _product_digest(root, "demo", stop))
        self.assertEqual(run_before, inputs_digest(root, "demo", capability="sim"))
        pkg = "H-demo-20260101-01"
        write(os.path.join(root, "demo", "input", "handoff", pkg, "docs", "new.md"),
              "当前包新增输入\n")
        self.assertNotEqual(before, _product_digest(root, "demo", stop))

    def test_review_report_mutation_and_duplicate_registration_rejected(self):
        root = self.instance(handoff=True)
        from framework.engine import EngineError, review_record
        from framework.engine.reviews import _review_record_ok
        from framework.state import state_read
        write(os.path.join(root, "demo", "testbench", "demo_dut", "tc", "demo_test.sv"),
              "class demo_test; endclass\n")
        report = review_report(root, "demo", 10)
        review_record(root, "demo", 10, author="a", reviewer="b", report=report)
        with self.assertRaises(EngineError):
            review_record(root, "demo", 10, author="a", reviewer="b", report=report)
        path = os.path.join(root, "demo", report)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("\n登记后追加内容\n")
        ok, reason, _ = _review_record_ok(root, "demo", state_read(root, "demo"), 10)
        self.assertFalse(ok)
        self.assertIn("已改变", reason)

    def test_review_must_be_newer_than_all_inputs(self):
        root = self.instance(handoff=True)
        from framework.engine import EngineError, review_record
        os.makedirs(os.path.join(root, "demo", "env_doc"), exist_ok=True)
        model = os.path.join(root, "demo", "model", "model.py")
        write(model, "# model\n")
        report = review_report(root, "demo", 8)
        future = time.time() + 20
        os.utime(model, (future, future))
        with self.assertRaises(EngineError) as caught:
            review_record(root, "demo", 8, author="a", reviewer="b", report=report)
        self.assertIn("全部输入", str(caught.exception))

    def test_decision_withdraw_requires_source_and_retreats_target(self):
        root = self.instance()
        from framework.engine import add_problem, commit_decision, withdraw_decision, EngineError
        from framework.state import state_read, state_txn, stop_row
        with state_txn(root, "demo", cmd="test_setup") as state:
            for sid in (1, 2):
                stop_row(state, sid)["state"] = "完成（审核通过）"
        pid = add_problem(root, "demo", "待裁决", 1, "初始方向", options="A|B")
        did = commit_decision(root, "demo", kind="方向", from_problem=pid, pick="A")
        with self.assertRaises(EngineError):
            withdraw_decision(root, "demo", did)
        pid = add_problem(root, "demo", "待裁决", 1, "是否撤回", options="撤回|保留")
        withdraw_decision(root, "demo", did, from_problem=pid, pick="撤回")
        state = state_read(root, "demo")
        self.assertEqual(stop_row(state, 1)["state"], "进行中")
        self.assertEqual(stop_row(state, 2)["state"], "进行中")

    def test_deferred_problem_blocks_reconfirmation_too(self):
        root = self.instance()
        from framework.engine import add_problem, problem_defer
        from framework.engine.milestones import _milestone_readiness
        from framework.flow import milestone
        from framework.state import state_read, state_txn
        pid = add_problem(root, "demo", "待裁决", 1, "推迟项", options="A|B")
        problem_defer(root, "demo", pid, "MV2")
        with state_txn(root, "demo", cmd="test_setup") as state:
            state.setdefault("milestones", {})["MV1"] = {"id": "MV1"}
        _, reasons = _milestone_readiness(root, "demo", state_read(root, "demo"), milestone("MV1"))
        self.assertTrue(any(pid in reason and "推迟" in reason for reason in reasons))

    def test_milestone_readiness_propagates_allow_violation(self):
        root = self.instance()
        from framework.engine.milestones import _milestone_readiness
        from framework.flow import milestone
        from framework.state import state_read, state_txn, stop_row
        from unittest import mock
        with state_txn(root, "demo", cmd="test_setup") as state:
            for sid in range(4, 11):
                stop_row(state, sid)["state"] = "完成（审核通过）"
            row = stop_row(state, 11)
            row["state"] = "已送审"
            row["allow_violation"] = True
        write(os.path.join(root, "demo", "milestone_notes", "MV2.md"), "- A\n- B\n- C\n")
        seen = []

        def check(root, name, state, sid, allow_violation=False):
            seen.append(allow_violation)
            return {"ok": True, "waiting_milestone": True, "milestone": "MV2",
                    "reasons": [], "review": ""}

        with mock.patch("framework.engine.milestones.auto_complete_check", side_effect=check):
            _milestone_readiness(root, "demo", state_read(root, "demo"), milestone("MV2"))
        self.assertEqual(seen, [True])

    def test_milestone_confirm_binds_current_review_pack(self):
        root = self.instance(handoff=True)
        from framework.engine import milestone_confirm
        from framework.engine.runtime import _product_digest
        from framework.flow import load
        from framework.review_pack import milestone_report
        from framework.state import state_read, state_txn, stop_row
        write(os.path.join(root, "demo", "input", "demo_input.md"), "# 输入\n")
        write(os.path.join(root, "demo", "vplan_doc", "demo_vplan.md"), VPLAN)
        write(os.path.join(root, "demo", "env_doc", "demo_env_arch.md"), "# 架构\n")
        write(os.path.join(root, "demo", "vplan_doc", "demo_case_plan.md"), CASE_PLAN)
        with state_txn(root, "demo", cmd="test_setup") as state:
            for sid in (1, 2, 3):
                row = stop_row(state, sid)
                row["state"] = "完成（审核通过）"
                row["fingerprint"] = _product_digest(root, "demo", load()["by_id"][sid])
        write(os.path.join(root, "demo", "milestone_notes", "MV1.md"), "- A\n- B\n- C\n")
        pack = milestone_report(root, "demo", "MV1")
        pack_path = os.path.join(root, "demo", "milestone_MV1.md")
        write(pack_path, pack)
        milestone_confirm(root, "demo", "MV1", pick="通过")
        record = state_read(root, "demo")["milestones"]["MV1"]
        self.assertTrue(record.get("review_pack_digest"))
        write(pack_path, pack + "\n过期后改动\n")
        from framework.engine import EngineError
        with self.assertRaises(EngineError) as caught:
            milestone_confirm(root, "demo", "MV1", pick="通过")
        self.assertIn("已过期", str(caught.exception))

    def test_l2_rejects_record_decision(self):
        root = self.instance()
        from framework.engine import commit_decision, item_open, item_end, EngineError
        did = commit_decision(root, "demo", kind="记录", content="记录：仅登记现象", stop=1)
        mid = item_open(root, "demo", "调试", "结构升级", side="tb")
        with self.assertRaises(EngineError):
            item_end(root, "demo", mid, level="L2", sync="改平台结构", decision=did)

    def test_signoff_rejects_trace_gap(self):
        root = self.instance()
        from framework.flow import load
        from framework.gates.signoff import scan
        from framework.state import state_read, sys_dir
        write(os.path.join(root, "demo", "vplan_doc", "demo_vplan.md"), VPLAN)
        matrix = ("# 矩阵\n\n| 功能点 | 来源 | 用例 | 覆盖 bin | 最近结果 | 状态 | 断点 |\n"
                  "|---|---|---|---|---|---|---|\n"
                  "| VP-DEMO-001 | A001 | CASE-DEMO-001 | cg_demo.basic | — | 缺口 | 回 V10 |\n")
        path = os.path.join(root, "demo", "vplan_doc", "demo_trace_matrix.md")
        write(path, matrix)
        findings = scan(root, "demo", load()["by_id"][16], state_read(root, "demo"), sys_dir(root, "demo"))
        self.assertTrue(any(item["rule"] == "SIGN1" and "未闭合" in item["detail"] for item in findings))
        write(path, matrix.replace("| 缺口 | 回 V10 |", "| 闭合 | — |"))
        findings = scan(root, "demo", load()["by_id"][16], state_read(root, "demo"), sys_dir(root, "demo"))
        self.assertFalse(any(item["rule"] == "SIGN1" for item in findings))

    def test_signoff_checks_frozen_evidence_bundle(self):
        root = self.instance(handoff=True)
        from framework.engine.runs import case_set_digest, file_evidence, run_inputs_digest
        from framework.flow import load
        from framework.gates.signoff import scan
        from framework.state import state_read, sys_dir
        from framework.tests.util import write
        write(os.path.join(root, "demo", "vplan_doc", "demo_vplan.md"), VPLAN)
        # 最终用例闭合证据：case_plan 覆盖功能点（高风险 VP 带压力/长随机视角）。
        write(os.path.join(root, "demo", "vplan_doc", "demo_case_plan.md"),
              "# 用例规划\n\n| CASE-ID | 功能点 | 场景 | 类型 | 配置 | 约束 ID | 判据 | "
              "覆盖 bin | 优先级 | 种子策略 | 状态 |\n|---|---|---|---|---|---|---|---|---|---|---|\n"
              "| CASE-DEMO-001 | VP-DEMO-001 | 基本 | directed | 默认 | — | scb | cg | P0 | 1 | 未开始 |\n"
              "| CASE-DEMO-002 | VP-DEMO-001 | 压力：长随机 | random | 默认 | R001 | scb | cg | P0 | 1 | 未开始 |\n")
        write(os.path.join(root, "demo", "vplan_doc", "demo_trace_matrix.md"),
              "# 矩阵\n\n| 功能点 | 来源 | 用例 | 覆盖 bin | 最近结果 | 状态 | 断点 |\n"
              "|---|---|---|---|---|---|---|\n"
              "| VP-DEMO-001 | A001 | CASE-DEMO-001 | cg_demo.basic | R001 | 闭合 | — |\n")
        write(os.path.join(root, "demo", "signoff", "demo_verif_signoff.md"), "# 签核 R001\n")
        # 基础 tc 目录先就位（case_set 摘要才非空），后续再用新增用例验证漂移。
        write(os.path.join(root, "demo", "testbench", "demo_dut", "tc", "demo_dut_tc_list.svh"),
              "CASE-DEMO-001\n")
        state = state_read(root, "demo")
        for row in state["stops"]:
            if 12 <= int(row["id"]) <= 15:
                row["state"] = "完成（审核通过）"
        case_set = case_set_digest(root, "demo")
        sim = {"id": "R001", "capability": "sim", "status": "pass",
               "scope": {"scenario": "sys", "tc": "", "final": True,
                         "case_set": case_set},
               "checks": {"full_regression": 1, "assert_fail": 0,
                          "tool_versions": {"sim": "v1", "uvm": "1.2"}},
               "evidence": dict(file_evidence(root, "demo"),
                                tool_versions={"sim": "v1", "uvm": "1.2"})}
        cov = {"id": "R002", "capability": "coverage", "status": "pass",
               "scope": {"final": True, "based_on_sim": "R001", "case_set": case_set},
               "checks": {}}
        cov["inputs_digest"] = run_inputs_digest(root, "demo", cov)
        sim["inputs_digest"] = run_inputs_digest(root, "demo", sim)
        state["runs"] = [sim, cov]
        findings = scan(root, "demo", load()["by_id"][16], state, sys_dir(root, "demo"))
        self.assertFalse(any(item["rule"] in ("SIGN1", "SIGN2", "SIGN6") for item in findings), findings)
        write(os.path.join(root, "demo", "testbench", "demo_dut", "tc", "new_test.sv"), "// changed\n")
        findings = scan(root, "demo", load()["by_id"][16], state, sys_dir(root, "demo"))
        self.assertTrue(any(item["rule"] == "SIGN2" and "不一致" in item["detail"] for item in findings))

    def test_coverage_requires_binding_and_uses_full_regression(self):
        root = self.instance(handoff=True)
        from framework.engine.runs import run_inputs_digest
        from framework.gates.coverage_gate import scan
        from framework.state import state_read, sys_dir
        state = state_read(root, "demo")
        full = {"id": "R001", "capability": "sim", "status": "pass",
                "scope": {"scenario": "sys", "tc": ""}, "checks": {}}
        coverage = {"id": "R003", "capability": "coverage", "status": "pass",
                    "scope": {"scenario": "sys", "based_on_sim": ""},
                    "checks": {"line": 100, "cond": 100, "fsm": 100, "tgl": 100, "func": 100}}
        coverage["inputs_digest"] = run_inputs_digest(root, "demo", coverage)
        gls = {"id": "R002", "capability": "sim", "status": "pass", "scope": {"scenario": "gls"}}
        state["runs"] = [full, gls, coverage]
        write(os.path.join(root, "demo", "evidence", "demo_cov_report.md"), "# 报告\n\n未覆盖归因：无。\n")
        findings = scan(root, "demo", {"id": 14}, state, sys_dir(root, "demo"))
        self.assertTrue(any(item["rule"] == "CC4" and "未绑定" in item["detail"] for item in findings))
        coverage["scope"]["based_on_sim"] = "R001"
        coverage["inputs_digest"] = run_inputs_digest(root, "demo", coverage)
        findings = scan(root, "demo", {"id": 14}, state, sys_dir(root, "demo"))
        self.assertFalse(any(item["rule"] == "CC4" for item in findings), findings)

    def test_review_archive_uses_sidecar_without_mutating_report(self):
        root = self.instance(handoff=True)
        from framework.engine import archive_review, review_record
        from framework.engine.runtime import _product_digest
        from framework.flow import load
        from framework.state import state_read, state_txn, stop_row
        write(os.path.join(root, "demo", "input", "demo_input.md"), "# 输入\n")
        write(os.path.join(root, "demo", "vplan_doc", "demo_vplan.md"), VPLAN)
        report = review_report(root, "demo", 1)
        review_record(root, "demo", 1, author="a", reviewer="b", report=report)
        with state_txn(root, "demo", cmd="test_setup") as state:
            row = stop_row(state, 1)
            row["state"] = "完成（审核通过）"
            row["fingerprint"] = _product_digest(root, "demo", load()["by_id"][1])
        path = os.path.join(root, "demo", report)
        with open(path, "rb") as fh:
            before = fh.read()
        archive_rel = archive_review(root, "demo", 1, report, "全部发现已关闭")
        with open(path, "rb") as fh:
            self.assertEqual(fh.read(), before)
        with open(os.path.join(root, "demo", archive_rel), encoding="utf-8") as fh:
            archive = json.load(fh)
        self.assertEqual(archive["product_digest"], stop_row(state_read(root, "demo"), 1)["fingerprint"])
        self.assertIn("全部发现已关闭", archive["conclusion"])

    def test_trace_renderer_emits_gate_compliant_document(self):
        root = self.instance()
        from framework.trace import TraceMatrix
        from framework.gates.docs import check_bloat, check_chapters, check_placeholders
        from framework.gates.vplan import scan_trace
        from framework.flow import load
        from framework.state import state_read, sys_dir
        write(os.path.join(root, "demo", "vplan_doc", "demo_vplan.md"), VPLAN)
        write(os.path.join(root, "demo", "vplan_doc", "demo_case_plan.md"), CASE_PLAN)
        text = TraceMatrix(sys_dir(root, "demo"), state_read(root, "demo")).markdown()
        rel = "vplan_doc/demo_trace_matrix.md"
        write(os.path.join(root, "demo", rel), text)
        self.assertIn("生成物，请勿手改", text)
        self.assertIn("重生成", text)
        self.assertEqual(check_bloat(text, rel), [])
        self.assertEqual(check_placeholders(text, rel), [])
        self.assertEqual(check_chapters(text, rel, 3, "demo"), [])
        self.assertEqual(scan_trace(root, "demo", load()["by_id"][3], state_read(root, "demo"),
                                    sys_dir(root, "demo")), [])

    def test_docs_reject_extra_chapter_column_and_process_text(self):
        from framework.gates.docs import check_bloat, check_chapters, check_columns
        text = VPLAN + "\n## 9 自造章节\n\n正文。\n"
        # vplan 文档的章节模型范围是停点 2（VPLAN：功能、清单与约束）。
        self.assertTrue(any(item["rule"] == "S1" for item in check_chapters(text, "vplan_doc/demo_vplan.md", 2)))
        self.assertTrue(any(item["rule"] == "P2" for item in check_bloat("正文下一步再改", "x.md")))
        table = "| VP-ID | 功能点 | 额外列 |\n|---|---|---|\n| VP-DEMO-001 | x | y |\n"
        self.assertTrue(any(item["rule"] == "S6" for item in check_columns(table, "x.md")))

    def test_review_pack_scopes_and_deduplicates_projection(self):
        from framework.review_pack import _record_lines
        state = {"stops": [
            {"id": 1, "reviews": [
                {"kind": "vspec_review", "digest": "old", "report": "report/old.md"},
                {"kind": "vspec_review", "digest": "new", "report": "report/new.md"},
            ]},
            {"id": 16, "reviews": [{"kind": "signoff_review", "digest": "sign", "report": "report/sign.md"}]},
        ]}
        lines = _record_lines(state, [16])
        self.assertEqual(len(lines), 1)
        self.assertIn("report/sign.md", lines[0])
        self.assertNotIn("report/new.md", lines[0])


if __name__ == "__main__":
    unittest.main()
