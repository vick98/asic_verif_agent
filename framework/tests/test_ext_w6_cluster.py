# 作者：vick
# 邮箱：ykun@yk9811.com

"""失败签名 + 聚类进回归台账（sentinel-dv 思路移植）。

覆盖（不跑仿真、不碰外部工具）：
① 9 类有序分类：seed crash / UVM_FATAL / 超时 / 断言 / 比对失配 / RAL /
   X 态 / 环境错误 / 其他 的正例，与"先专后泛"的次序反例（崩溃行的
   UVM_FATAL 字样、fatal 文本里的 mismatch、timeout 与 assertion 同现）；
② 归一化签名稳定性：seed/时间戳/路径/行号/数字变化签名不变，不同失败形态
   签名不同；case record 里预存字段优先（口径一致），旧记录现算（兼容）；
③ cluster_case_records：按数量降序输出 top 聚类、代表失败 case_id 确定性、
   无首错记录跳过、limit 截取；
④ engine/runs.py 失败记录处最小接入：sim fail 运行挂 failure_clusters
   （SEED_CRASH → seed_crash 聚类），pass 运行不加字段；
⑤ CLI：case record 写盘自动带 category/tags/signature（无首错不带）、
   `case cluster` 列表面输出 top 聚类与 --run 过滤、--help 口径。
"""

import json
import os
import subprocess
import sys
import unittest

from framework.engine.clusters import (
    CATEGORIES,
    case_failure_fields,
    classify,
    cluster_case_records,
    cluster_failures,
    failure_signature,
    normalize_summary,
)
from framework.engine.runs import record_run
from framework.state import init_sys, state_read
from framework.tests.util import RepoTest, write


def _run_cli(root, *argv):
    return subprocess.run([sys.executable, "script/framework.py"] + list(argv),
                          cwd=root, env=dict(os.environ, ADF_ROOT=root),
                          capture_output=True, text=True)


def _record(root, name, case_id):
    path = os.path.join(root, name, "cases", case_id + ".json")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


class ClassifyTest(unittest.TestCase):
    # ------------------------------------------------------------- 正例全覆盖
    def test_positive_for_all_nine_categories(self):
        positives = {
            "seed_crash": "SEED_CRASH seed=3 op_add2_tc_tp1_test rc=2",
            "uvm_fatal": "UVM_FATAL @ 1200ns: op_add2_tb.sv(88): phase jump",
            "timeout": "Timeout waiting for pre_reset phase to end",
            "assertion": "UVM_ERROR: assertion failed: CK-001 (y_out == a_in + b_in)",
            "mismatch": "scb mismatch: expected 0x1f got 0x2a",
            "ral": "RAL mirror update failed for reg CTRL",
            "xprop": "output y_out contains X after reset",
            "env_error": "UVM_ERROR: null object dereference in driver",
            "other": "整体流程结束但未通过（无可归类字样）",
        }
        for category, text in positives.items():
            result = classify(text)
            self.assertEqual(result["category"], category, text)
            self.assertIn(category, result["tags"])
            self.assertTrue(result["reason"].startswith("RULE_"), text)
        self.assertEqual(len(positives), len(CATEGORIES))

    def test_seed_crash_variants(self):
        for text in ("segmentation fault at address 0x10",
                     "simulator killed by SIGSEGV",
                     "core dumped in op_add2_tb",
                     "seed=7 op_test rc=139"):
            self.assertEqual(classify(text)["category"], "seed_crash", text)

    def test_timeout_variants_including_wall_timeout(self):
        result = classify("wall_timeout：超过 wall 上限 3600s")
        self.assertEqual(result["category"], "timeout")
        self.assertIn("wall", result["tags"])
        self.assertEqual(classify("UVM_ERROR: no activity for 1000ns")["category"],
                         "timeout")

    def test_env_error_covers_compile_and_infra(self):
        self.assertEqual(classify("syntax error near 'endmodule'")["tags"],
                         ["env_error", "compile"])
        self.assertEqual(classify("elaboration failed: unresolved reference")["category"],
                         "env_error")
        self.assertEqual(classify("UVM_ERROR: uvm_config_db 没有 set M_MODE")["category"],
                         "env_error")

    def test_tags_carry_detail(self):
        self.assertIn("scoreboard", classify("scb mismatch: got 1 expected 0")["tags"])
        self.assertIn("refm", classify("refm 比对不一致: 参考模型 y 与 RTL y")["tags"])
        self.assertIn("assert:CK-001",
                      classify("assertion failed: CK-001 (y_out == expected)")["tags"])
        # 提不出断言名时不造标签（failed/failure 不是名字）。
        self.assertNotIn("assert:failed",
                         classify("assertion failed in driver")["tags"])

    # ------------------------------------------------- 次序反例（先专后泛）
    def test_order_seed_crash_beats_fatal_and_mismatch(self):
        self.assertEqual(classify("SEED_CRASH seed=1 test=op_test rc=1 UVM_FATAL")["category"],
                         "seed_crash")
        self.assertEqual(classify("crash during scb mismatch")["category"], "seed_crash")

    def test_order_fatal_beats_mismatch(self):
        self.assertEqual(classify("UVM_FATAL: scoreboard mismatch in report_phase")["category"],
                         "uvm_fatal")

    def test_order_timeout_beats_assertion(self):
        self.assertEqual(classify("timeout waiting for assertion CK-001")["category"],
                         "timeout")

    def test_order_mismatch_beats_ral(self):
        # 比对失配先于 RAL：寄存器读回值不一致按 mismatch 分诊。
        self.assertEqual(classify("RAL readback mismatch: got 0x1 expected 0x0")["category"],
                         "mismatch")

    def test_other_is_fallback_and_never_empty(self):
        result = classify("")
        self.assertEqual(result["category"], "other")
        self.assertEqual(result["tags"], ["other"])


class SignatureTest(unittest.TestCase):
    SAME_ERROR = ("UVM_ERROR @ {t}: testbench/op_add2/op_add2_scb.sv({line}):"
                  " scb mismatch seed={seed} expected {exp} got {got}")

    def test_signature_stable_across_variable_parts(self):
        base = failure_signature(self.SAME_ERROR.format(
            t="1234ns", line=56, seed=101, exp="0x1f", got="0x2a"))
        variants = [
            self.SAME_ERROR.format(t="9999us", line=102, seed=202, exp="0x33", got="0x44"),
            self.SAME_ERROR.format(t="1.5ms", line=7, seed=3, exp="0x1", got="0x2"),
        ]
        for text in variants:
            self.assertEqual(failure_signature(text)[2], base[2], text)
        self.assertEqual(base[0], "mismatch")
        self.assertEqual(len(base[2]), 16)

    def test_signature_stable_across_paths_and_line_numbers(self):
        base = failure_signature("mismatch at /home/dev/work/tb/op_add2_scb.sv line 56")
        other = failure_signature("mismatch at testbench/op_add2_scb.sv line 999")
        self.assertEqual(base[2], other[2])

    def test_signature_stable_across_case(self):
        self.assertEqual(failure_signature("SCB MISMATCH: got 0x2")[2],
                         failure_signature("scb mismatch: got 0x2")[2])

    def test_signature_differs_for_different_shapes(self):
        self.assertNotEqual(failure_signature("timeout waiting for phase")[2],
                            failure_signature("scb mismatch: got 1")[2])
        self.assertNotEqual(failure_signature("SEED_CRASH seed=1 test=t rc=2")[2],
                            failure_signature("UVM_FATAL: phase jump")[2])

    def test_normalize_summary_strips_variable_parts(self):
        summary = normalize_summary(
            "UVM_ERROR @ 120ns: [CASE_END] tb/op_add2_scb.sv(3): "
            "mismatch +SEED=42 expected 0x1f got 0x2a at 2026-11-06 22:14:56")
        self.assertNotIn("120ns", summary)
        self.assertNotIn("0x1f", summary)
        self.assertNotIn("2026", summary)
        self.assertNotIn("op_add2_scb.sv", summary)
        self.assertIn("mismatch", summary)
        self.assertEqual(normalize_summary(""), "")


class ClusterCaseRecordsTest(unittest.TestCase):
    def _record(self, detail, **extra):
        record = {"first_error": {"detail": detail}}
        record.update(extra)
        return record

    def test_clusters_sorted_by_count_with_deterministic_representative(self):
        pairs = [
            ("CASE-B-002", self._record("scb mismatch: expected 0x1 got 0x2")),
            ("CASE-A-001", self._record("scb mismatch: expected 0x3 got 0x4")),
            ("CASE-C-003", self._record("scb mismatch: expected 0x5 got 0x6")),
            ("CASE-D-004", self._record("Timeout waiting for phase")),
            ("CASE-E-005", self._record("Timeout waiting for phase")),
        ]
        report = cluster_case_records(pairs)
        self.assertEqual(report["cases"], 5)
        self.assertEqual(report["failures"], 5)
        self.assertEqual(report["groups"], 2)
        top = report["clusters"][0]
        self.assertEqual(top["count"], 3)
        self.assertEqual(top["category"], "mismatch")
        # 代表失败 case_id 取字典序最小：同一输入重复调用结果一致。
        self.assertEqual(top["representative"], "CASE-A-001")
        self.assertEqual(report["clusters"][1]["category"], "timeout")
        self.assertEqual(report["clusters"][1]["count"], 2)
        self.assertEqual(report["clusters"], cluster_case_records(pairs)["clusters"])

    def test_old_records_without_fields_are_computed_and_preferring_stored_fields(self):
        old = self._record("scb mismatch: got 2 expected 1")
        self.assertNotIn("signature", old)
        fresh = self._record("scb mismatch: got 9 expected 8",
                             category="mismatch", tags=["mismatch"],
                             signature=case_failure_fields(
                                 "scb mismatch: got 8 expected 7")["signature"])
        report = cluster_case_records([("CASE-OLD", old), ("CASE-NEW", fresh)])
        self.assertEqual(report["groups"], 1)
        self.assertEqual(report["clusters"][0]["count"], 2)

    def test_records_without_first_error_are_skipped(self):
        pairs = [
            ("CASE-PASS", {"first_error": {"detail": ""}}),
            ("CASE-NOKEY", {"test": "op_test"}),
            ("CASE-FAIL", self._record("SEED_CRASH seed=1 test=t rc=2")),
        ]
        report = cluster_case_records(pairs)
        self.assertEqual(report["cases"], 3)
        self.assertEqual(report["failures"], 1)
        self.assertEqual(report["clusters"][0]["category"], "seed_crash")

    def test_limit_keeps_top_only_but_groups_counts_all(self):
        pairs = [("C%d" % i, self._record("scb mismatch: got %d expected %d" % (i, i + 1)))
                 for i in range(5)]
        pairs += [("T%d" % i, self._record("timeout waiting")) for i in range(2)]
        report = cluster_case_records(pairs, limit=1)
        self.assertEqual(report["groups"], 2)
        self.assertEqual(len(report["clusters"]), 1)
        self.assertEqual(report["clusters"][0]["count"], 5)

    def test_empty_input(self):
        report = cluster_case_records([])
        self.assertEqual(report, {"cases": 0, "failures": 0, "groups": 0,
                                  "clusters": []})


class ClusterFailuresTest(unittest.TestCase):
    def test_crash_lines_cluster_together(self):
        clusters = cluster_failures([
            "seed=1 op_add2_tc_tp1_test rc=2",
            "seed=2 op_add2_tc_tp1_test rc=139",
            "RESULT FAIL ×2（seed=9）",
        ])
        self.assertEqual(clusters[0]["category"], "seed_crash")
        self.assertEqual(clusters[0]["count"], 2)
        self.assertEqual(len(clusters), 2)

    def test_limit_and_empty(self):
        self.assertEqual(cluster_failures([], limit=3), [])
        self.assertEqual(cluster_failures(["", "  "]), [])
        clusters = cluster_failures(["timeout", "timeout", "scb mismatch"])
        self.assertEqual(len(clusters), 2)
        # limit 只截取条数，top 聚类的签名与类别不变。
        top = cluster_failures(["timeout", "scb mismatch"], limit=1)
        self.assertEqual([(c["category"], c["signature"]) for c in top],
                         [(clusters[0]["category"], clusters[0]["signature"])])


class RecordRunClusterTest(RepoTest):
    def test_failed_sim_run_gets_failure_clusters(self):
        root = self.copy()
        init_sys(root, "demo")
        rid = record_run(root, "demo", {
            "capability": "sim", "status": "fail", "summary": "回归失败",
            "checks": {"crashes": ["seed=1 op_test rc=2", "seed=2 op_test rc=2"],
                       "result_fail": 1},
            "scope": {"scenario": "sys", "seeds": ["1", "2"]},
        })
        run = next(r for r in state_read(root, "demo")["runs"] if r["id"] == rid)
        clusters = run["failure_clusters"]
        self.assertEqual(clusters[0]["category"], "seed_crash")
        self.assertEqual(clusters[0]["count"], 2)

    def test_pass_run_has_no_cluster_field(self):
        root = self.copy()
        init_sys(root, "demo")
        rid = record_run(root, "demo", {
            "capability": "sim", "status": "pass", "summary": "全过",
            "checks": {"result_pass": 4}, "scope": {"scenario": "sys"},
        })
        run = next(r for r in state_read(root, "demo")["runs"] if r["id"] == rid)
        self.assertNotIn("failure_clusters", run)


class CaseCliTest(RepoTest):
    def setUp(self):
        super().setUp()
        self.root = self.copy()
        init_sys(self.root, "demo")

    def test_record_writes_signature_fields(self):
        proc = _run_cli(self.root, "case", "demo", "record", "--case-id", "CASE-demo-0001-s1",
                        "--test", "demo_dut_tc_basic", "--seed", "1",
                        "--first-error", "scb mismatch: expected 0x1 got 0x2")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        record = _record(self.root, "demo", "CASE-demo-0001-s1")
        self.assertEqual(record["category"], "mismatch")
        self.assertIn("scoreboard", record["tags"])
        self.assertEqual(record["signature"],
                         case_failure_fields("scb mismatch: expected 0x1 got 0x2")["signature"])

    def test_record_without_first_error_has_no_signature_fields(self):
        proc = _run_cli(self.root, "case", "demo", "record", "--case-id", "CASE-demo-0002-s1",
                        "--test", "demo_dut_tc_basic", "--seed", "2")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        record = _record(self.root, "demo", "CASE-demo-0002-s1")
        self.assertNotIn("category", record)
        self.assertNotIn("signature", record)

    def test_case_cluster_orders_top_clusters(self):
        write(os.path.join(self.root, "demo", "cases", "CASE-A.json"),
              json.dumps({"case_id": "CASE-A", "first_error": {"detail": "scb mismatch"}},
                         ensure_ascii=False))
        write(os.path.join(self.root, "demo", "cases", "CASE-B.json"),
              json.dumps({"case_id": "CASE-B", "first_error": {"detail": "scb mismatch"}},
                         ensure_ascii=False))
        write(os.path.join(self.root, "demo", "cases", "CASE-C.json"),
              json.dumps({"case_id": "CASE-C",
                          "first_error": {"detail": "Timeout waiting for phase"}},
                         ensure_ascii=False))
        # 旧记录兼容：没有 category/signature 字段也照常聚类。
        proc = _run_cli(self.root, "case", "demo", "cluster")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = proc.stdout.strip().splitlines()
        self.assertIn("case 3 条，失败首错 3 条，聚类 2 组", lines[0])
        self.assertRegex(lines[1], r"^1\. \[mismatch\] ×2 sig=\w{16} 代表 CASE-A$")
        self.assertRegex(lines[2], r"^   摘要：scb mismatch$")
        self.assertIn("[timeout] ×1", lines[3])

    def test_case_cluster_filters_by_run(self):
        write(os.path.join(self.root, "demo", "cases", "CASE-R.json"),
              json.dumps({"case_id": "CASE-R", "run_id": "R001",
                          "first_error": {"detail": "SEED_CRASH seed=1 test=t rc=2"}},
                         ensure_ascii=False))
        proc = _run_cli(self.root, "case", "demo", "cluster", "--run", "R001")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("（run=R001）", proc.stdout)
        self.assertIn("[seed_crash] ×1", proc.stdout)
        empty = _run_cli(self.root, "case", "demo", "cluster", "--run", "R009")
        self.assertEqual(empty.returncode, 0, empty.stderr)
        self.assertIn("R009 没有绑定 case record", empty.stdout)

    def test_case_cluster_empty_ledger(self):
        proc = _run_cli(self.root, "case", "demo", "cluster")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("case 0 条，失败首错 0 条，聚类 0 组", proc.stdout)

    def test_help_mention_cluster(self):
        case_help = _run_cli(self.root, "case", "--help")
        self.assertEqual(case_help.returncode, 0, case_help.stderr)
        self.assertIn("cluster", case_help.stdout)
        cluster_help = _run_cli(self.root, "case", "cluster", "--help")
        self.assertEqual(cluster_help.returncode, 0, cluster_help.stderr)
        self.assertIn("--run", cluster_help.stdout)
        self.assertIn("--top", cluster_help.stdout)


if __name__ == "__main__":
    unittest.main()
