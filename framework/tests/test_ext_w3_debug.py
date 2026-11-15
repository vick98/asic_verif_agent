# 作者：vick
# 邮箱：ykun@yk9811.com

"""外部借鉴落地：调试证据结构化 + dry-run replay 命令生成。

覆盖（sentinel-dv 借鉴项 ②③）：
① `item set --evidence-span`：行区间解析（裸区间 / <路径>:<起>-<止>）、文件型证据
   sha256、{kind, path, span, hash} 结构化条目落进调试事项（evidence_ref）；
② R 号证据整条引用：不吃 span、点名给 R 号标区间直接报错；
③ 事件日志留痕：item set / item end 的事件带 span 与 sha256 短摘；
④ `replay-gen --repro-cmd`：从 cases/<case_id>.json 或 R 号运行记录生成一条**不执行**
   的复现命令文本——只读台账、不写文件、不跑仿真（与"入账运行只经 run"红线同构）；
⑤ CLI 口径：item --help 带 --evidence-span，replay-gen --help 带 --repro-cmd。
"""

import hashlib
import json
import os
import subprocess
import sys
import unittest

from framework.engine import EngineError, item_open, item_set
from framework.engine.runs import record_run
from framework.state import init_sys, load_state, state_read
from framework.tests.util import RepoTest, write


def _sha256(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _events_text(root, name):
    path = os.path.join(root, name, "events.jsonl")
    if not os.path.isfile(path):
        return ""
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _run_cli(root, *argv):
    return subprocess.run([sys.executable, "script/framework.py"] + list(argv),
                          cwd=root, env=dict(os.environ, ADF_ROOT=root),
                          capture_output=True, text=True)


class EvidenceSpanTest(RepoTest):
    def setUp(self):
        super().setUp()
        self.root = None
        self.root = self.copy()
        init_sys(self.root, "demo")
        # 证据文件：10 行，行 3-7 是"关键区间"。
        write(os.path.join(self.root, "demo", "evidence", "extract.log"),
              "".join("line %d\n" % i for i in range(1, 11)))
        self.mid = item_open(self.root, "demo", "调试", "首错定位", side="tb")

    def refs(self):
        state = state_read(self.root, "demo")
        return state["items"][0].get("evidence_ref") or []

    def test_file_evidence_gets_kind_path_span_hash(self):
        item_set(self.root, "demo", self.mid, "挂波形导出",
                 evidence=["evidence/extract.log"], spans=["3-7"])
        self.assertEqual(self.refs(), [{
            "kind": "file", "path": "evidence/extract.log",
            "span": [3, 7], "hash": _sha256(os.path.join(self.root, "demo", "evidence", "extract.log")),
        }])
        # 字符串证据桶保持原样（旧渲染与事件日志兼容）。
        state = state_read(self.root, "demo")
        self.assertEqual(state["items"][0]["evidence"], ["evidence/extract.log"])

    def test_qualified_span_and_no_span_file_entry(self):
        item_set(self.root, "demo", self.mid, "分两条挂",
                 evidence=["evidence/extract.log"],
                 spans=["evidence/extract.log:1-2", "evidence/extract.log:8-9"])
        self.assertEqual([(r["span"][0], r["span"][1]) for r in self.refs()],
                         [(1, 2), (8, 9)])
        # 不带 span 的文件型证据也落结构化条目（span 为空、hash 照算）。
        item_set(self.root, "demo", self.mid, "再挂一次不带区间",
                 evidence=["evidence/extract.log"])
        spans = {(r["span"] or [None])[0] for r in self.refs()}
        self.assertIn(None, spans)

    def test_repeat_set_does_not_duplicate_entries(self):
        for _ in range(2):
            item_set(self.root, "demo", self.mid, "同一说法",
                     evidence=["evidence/extract.log"], spans=["3-7"])
        self.assertEqual(len(self.refs()), 1)

    def test_run_evidence_is_whole_reference(self):
        item_set(self.root, "demo", self.mid, "挂运行记录", evidence=["R012"])
        self.assertEqual(self.refs(),
                         [{"kind": "run", "path": "R012", "span": None, "hash": None}])
        # R 号不按行取证据：点名标区间是误用，直接报错不静默丢弃。
        with self.assertRaises(EngineError):
            item_set(self.root, "demo", self.mid, "误用", evidence=["R012"],
                     spans=["R012:1-9"])

    def test_malformed_span_rejected(self):
        for bad in ("0-3", "7-3", "abc", "1-", "evidence/x.log:0-2"):
            with self.assertRaises(EngineError):
                item_set(self.root, "demo", self.mid, "坏区间",
                         evidence=["evidence/extract.log"], spans=[bad])
        self.assertEqual(self.refs(), [])

    def test_missing_file_stays_ref_without_fake_hash(self):
        item_set(self.root, "demo", self.mid, "还没生成的路径",
                 evidence=["evidence/late.log"], spans=["1-2"])
        self.assertEqual(self.refs(), [{
            "kind": "ref", "path": "evidence/late.log", "span": [1, 2], "hash": None,
        }])

    def test_events_carry_span_and_hash_and_end_logs_refs(self):
        item_set(self.root, "demo", self.mid, "挂证据",
                 evidence=["evidence/extract.log", "R012"], spans=["3-7"])
        events = _events_text(self.root, "demo")
        self.assertIn("行3-7 sha256 ", events)
        from framework.engine import item_end
        item_end(self.root, "demo", self.mid, "L0")
        tail = _events_text(self.root, "demo").rstrip().splitlines()[-1]
        self.assertIn("行3-7 sha256", tail)
        self.assertIn("R012", tail)

    def test_cli_item_set_writes_structured_entry(self):
        proc = _run_cli(self.root, "item", "demo", "set", "--id", self.mid,
                        "--text", "CLI 挂证据",
                        "--evidence", "evidence/extract.log",
                        "--evidence-span", "3-7")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        entry = load_state(self.root, "demo")["items"][0]
        self.assertEqual(entry["evidence_ref"][0]["kind"], "file")
        self.assertEqual(entry["evidence_ref"][0]["span"], [3, 7])
        listing = _run_cli(self.root, "item", "demo", "list")
        self.assertIn("行3-7", listing.stdout)
        self.assertIn("sha256", listing.stdout)


class ReplayCmdTest(RepoTest):
    def setUp(self):
        super().setUp()
        self.root = None
        self.root = self.copy()
        init_sys(self.root, "demo")
        self.case_id = "CASE-demo-0001-s4721"
        write(os.path.join(self.root, "demo", "cases", self.case_id + ".json"),
              json.dumps({
                  "case_id": self.case_id, "test": "demo_dut_tc_basic",
                  "seed": "4721", "regression": "manual",
                  "run_id": "", "versions": {"tb": "x"},
                  "config": {"M_MODE": "burst"}, "first_error": {"detail": "mismatch"},
              }, ensure_ascii=False))

    def test_cmd_from_case_record_is_dry_run_text(self):
        before = sorted(os.listdir(os.path.join(self.root, "demo", "cases")))
        proc = _run_cli(self.root, "replay-gen", "demo", "--repro-cmd", self.case_id)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            proc.stdout.strip(),
            "python3 script/framework.py run sim --sys demo --tc demo_dut_tc_basic"
            " --seed 4721  # config: M_MODE=burst"
            "（case record 记录的配置；宏类配置用 --define 透传）")
        # 只生成命令文本：不写任何派生物、不执行仿真。
        self.assertEqual(sorted(os.listdir(os.path.join(self.root, "demo", "cases"))), before)

    def test_cmd_from_run_record_scope(self):
        rid = record_run(self.root, "demo", {
            "capability": "sim", "status": "pass", "summary": "单用例",
            "scope": {"scenario": "module", "module": "demo_dut",
                      "tc": "demo_dut_tc_basic", "seeds": ["4721", "8"],
                      "defines": ["G1=2", "G2"]},
        })
        proc = _run_cli(self.root, "replay-gen", "demo", "--repro-cmd", rid)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            proc.stdout.strip(),
            "python3 script/framework.py run sim --sys demo --scenario module"
            " --module demo_dut --tc demo_dut_tc_basic --seed 4721"
            " --define G1=2 --define G2")
        # 复现命令取第一个 seed：单用例单 seed 才能对"同一条首错"。
        self.assertNotIn("--seed 8", proc.stdout)

    def test_cmd_prefers_case_record_bound_to_run(self):
        rid = record_run(self.root, "demo", {
            "capability": "sim", "status": "fail", "summary": "回归",
            "scope": {"scenario": "sys", "tc": "", "seeds": ["999"]},
        })
        record = json.loads(open(os.path.join(self.root, "demo", "cases",
                                              self.case_id + ".json"),
                                 encoding="utf-8").read())
        record["run_id"] = rid
        write(os.path.join(self.root, "demo", "cases", self.case_id + ".json"),
              json.dumps(record, ensure_ascii=False))
        proc = _run_cli(self.root, "replay-gen", "demo", "--repro-cmd", rid)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        # 绑定该 R 号的 case record 优先：首错上下文在 case record 里。
        self.assertIn("--tc demo_dut_tc_basic --seed 4721", proc.stdout)

    def test_cmd_full_regression_without_case_errors(self):
        rid = record_run(self.root, "demo", {
            "capability": "sim", "status": "fail", "summary": "全量回归",
            "scope": {"scenario": "sys", "tc": "", "seeds": []},
        })
        proc = _run_cli(self.root, "replay-gen", "demo", "--repro-cmd", rid)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("没记到用例/seed", proc.stderr)

    def test_cmd_unknown_refs_error(self):
        proc = _run_cli(self.root, "replay-gen", "demo", "--repro-cmd", "R999")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("R999", proc.stderr)
        proc = _run_cli(self.root, "replay-gen", "demo", "--repro-cmd", "CASE-nope")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("找不到 case record", proc.stderr)

    def test_cmd_never_touches_state(self):
        before = open(os.path.join(self.root, "demo", "state.json"),
                      encoding="utf-8").read()
        _run_cli(self.root, "replay-gen", "demo", "--repro-cmd", self.case_id)
        self.assertEqual(open(os.path.join(self.root, "demo", "state.json"),
                              encoding="utf-8").read(), before)


class HelpSurfaceTest(RepoTest):
    """验收③：--help 口径正确，只看帮助、不写任何实例。"""

    def test_item_help_mentions_evidence_span(self):
        root = self.copy()
        proc = _run_cli(root, "item", "--help")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("--evidence-span", proc.stdout)
        self.assertIn("{kind,path,span,hash}", proc.stdout)

    def test_replay_gen_help_mentions_cmd(self):
        root = self.copy()
        proc = _run_cli(root, "replay-gen", "--help")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("--repro-cmd", proc.stdout)
        self.assertIn("不执行", proc.stdout)


if __name__ == "__main__":
    unittest.main()
