# 作者：vick
# 邮箱：ykun@yk9811.com

"""引擎层修复回归（16 停点模型的引擎债务）：审查发现的六个场景 + 红线挂点。

覆盖审查修复项：
① state.py 加载期 reconcile：缺停点行的存量 state.json 加载后行齐（status/tick
   不再 KeyError），补行事件随写命令落 events.jsonl（seq 走真实分配器），
   verify_state 点名盘上差异并指路；
② problems._evidence_ref 按 flow.stop_review(sid) 现值匹配：vspec_review 停点
   （行 1）的审查记录能作 problem close 的 review:<停点> 证据；
③ stops._tick_auto_complete 相位④：上游依赖闭包未定稿时不复核恢复、保留级联
   标记并给出说明；上游定稿后同一现场能恢复（隔离出前提本身的作用）；
④ tick._render_status 全完成文案条数由 flow.stop_ids() 推导（不写死"十二条"）；
⑤ advance 无效目标抛 EngineError（CLI 转 exit 1），状态不变；保留用法不受影响；
⑥ locks.registry_txn：并发 grant 不丢条目（读-改-写全程 fcntl 排他锁）。
另附：COV 规则豁免挂 cov_threshold_down 红线（problems.add_waiver）。
"""

import json
import os
import subprocess
import sys
import threading
import unittest
from unittest import mock

from framework.tests.util import RepoTest, doc, review_report, write


VPLAN = doc("demo 验证计划", [
    ("验证范围与不验证范围", "验证 demo_dut 的功能；不验证模拟部分。"),
    ("功能点清单",
     "| VP-ID | 功能点 | 来源 | 模块 | 风险 | 验证引擎 | 通过准则 | 覆盖 bin |\n"
     "|---|---|---|---|---|---|---|---|\n"
     "| VP-DEMO-001 | 复位释放后输出有效 | A001 | demo_dut | 高 | scb | scb 比对 + sva | cg_demo.basic |"),
])


def _load_state_file(root, name):
    path = os.path.join(root, name, "state.json")
    with open(path, encoding="utf-8") as fh:
        return path, json.load(fh)


def _save_state_file(path, state):
    write(path, json.dumps(state, ensure_ascii=False, indent=2) + "\n")


def _events(root, name):
    path = os.path.join(root, name, "events.jsonl")
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _craft_recover_scene(root, name, upstream_final):
    """把副本盘上的 state.json 摆成 tick 相位④的现场：

    - 行 1 完成（指纹=当前产物摘要，不触发指纹失效退回）；
    - 行 2 按 upstream_final 决定定稿（完成）或"未定稿"（进行中 + 被决策阻塞，
      让它在本 tick 里既不能完成也不能启动下游）；
    - 行 3 被级联退回：进行中 + cascaded_* 标记齐、cascaded_fingerprint 与当前
      产物一致（自身产物未变），是相位④的恢复候选。
    """
    from framework.flow import load as flow_load
    from framework.engine import _product_digest
    from framework.state import stop_row
    path, state = _load_state_file(root, name)
    model = flow_load()
    for sid in (1,) + ((2,) if upstream_final else ()):
        row = stop_row(state, sid)
        row["state"] = "完成（审核通过）"
        row["done_at"] = "2026-01-01 00:00:00"
        row["confirmed_at"] = row["done_at"]
        row["fingerprint"] = _product_digest(root, name, model["by_id"][sid])
    if not upstream_final:
        row = stop_row(state, 2)
        row["state"] = "进行中"
        row["remark"] = "上游 停点 1 变更待重推"
        # 决策阻塞挡住行 2 的相位③完成（上游"未定稿"要在 tick 结束后仍然成立）。
        state.setdefault("problems", []).append({
            "id": "I001", "kind": "阻断", "stop": 1, "text": "测试用上游未定稿",
            "source": "test", "time": "2026-01-01 00:00:00", "open": True,
            "options": [], "blocks": ["2"],
        })
    row = stop_row(state, 3)
    row["state"] = "进行中"
    row["remark"] = "上游 停点 1 变更待重推"
    row["cascaded_at"] = "2026-01-01 00:00:01"
    row["cascaded_from"] = 1
    row["cascaded_fingerprint"] = _product_digest(root, name, model["by_id"][3])
    _save_state_file(path, state)


# 相位③/④的判据（闸门、审查记录）与本测试无关：mock 掉 auto_complete_check，
# 专门验证"上游依赖闭包定稿"这条恢复前提本身。
_MOCK_CHECK = {"ok": True, "waiting_milestone": False, "milestone": "",
               "reasons": [], "review": "（测试 mock）"}


class ReconcileMissingStopsTest(RepoTest):
    def test_missing_rows_filled_on_load_and_event_auditable(self):
        root = self.copy()
        from framework.engine import set_handoff
        from framework.flow import stop_ids
        from framework.state import init_sys, state_read, stop_row, verify_state
        init_sys(root, "demo")
        # 模拟"模型 12 停点 → 16 停点扩容后的存量文件"：删掉副本盘上 13..16 的行。
        path, state = _load_state_file(root, "demo")
        state["stops"] = [row for row in state["stops"] if int(row["id"]) <= 12]
        _save_state_file(path, state)
        # 盘上缺行：verify_state 点名差异；只读加载后内存行齐（status 不再 KeyError）。
        ok, message = verify_state(root, "demo")
        self.assertFalse(ok)
        self.assertIn("停点行与 flow_model.yaml 不一致", message)
        self.assertIn("13、14、15、16", message)
        snapshot = state_read(root, "demo")
        self.assertEqual({int(row["id"]) for row in snapshot["stops"]}, set(stop_ids()))
        for sid in (13, 14, 15, 16):
            self.assertEqual(stop_row(snapshot, sid)["state"], "未开始")
        # 写命令把补行与补行事件一起落盘；事件 seq 接在日志最大值之后（真实分配器）。
        set_handoff(root, "demo", "恢复入口：先跑 status")
        persisted_path, persisted = _load_state_file(root, "demo")
        self.assertEqual(persisted_path, path)
        self.assertEqual({int(row["id"]) for row in persisted["stops"]}, set(stop_ids()))
        for sid in (13, 14, 15, 16):
            self.assertEqual(stop_row(persisted, sid)["state"], "未开始")
        events = _events(root, "demo")
        repairs = [event for event in events if event.get("action") == "停点补行"]
        self.assertEqual(len(repairs), 1)
        self.assertEqual(repairs[0]["seq"], max(event["seq"] for event in events))
        self.assertIn("13", repairs[0]["object"])
        self.assertTrue(all(int(event.get("seq") or 0) > 0 for event in events))
        ok, message = verify_state(root, "demo")
        self.assertTrue(ok, message)

    def test_reconcile_keeps_existing_rows_untouched(self):
        root = self.copy()
        from framework.flow import stop_ids
        from framework.state import init_sys, state_read, stop_row
        init_sys(root, "demo")
        path, state = _load_state_file(root, "demo")
        stop_row(state, 2)["state"] = "进行中"
        stop_row(state, 2)["remark"] = "手工标注"
        state["stops"] = [row for row in state["stops"] if int(row["id"]) != 16]
        _save_state_file(path, state)
        snapshot = state_read(root, "demo")
        self.assertEqual({int(row["id"]) for row in snapshot["stops"]}, set(stop_ids()))
        self.assertEqual(stop_row(snapshot, 2)["state"], "进行中")
        self.assertEqual(stop_row(snapshot, 2)["remark"], "手工标注")
        self.assertEqual(stop_row(snapshot, 16)["state"], "未开始")


class ReviewEvidenceKindTest(RepoTest):
    def test_vspec_review_record_closes_problem(self):
        root = self.copy()
        from framework.engine import add_problem, close_problem, review_record
        from framework.state import init_sys, state_read, stop_row
        init_sys(root, "demo")
        write(os.path.join(root, "demo", "vplan_doc", "demo_vplan.md"), VPLAN)
        pid = add_problem(root, "demo", "阻断", 1, "行 1 产物有阻断：功能点缺验收准则")
        report = review_report(root, "demo", 1)
        review_record(root, "demo", 1, author="author-01", reviewer="reviewer-02",
                      report=report)
        # 行 1 的 review: 是 vspec_review：审查记录落库后必须能作 close 证据
        #（旧实现只认 spec_review/tb_review，行 1/2/3/5/9/16 的记录永远匹配不上）。
        self.assertEqual(stop_row(state_read(root, "demo"), 1)["reviews"][0]["kind"],
                         "vspec_review")
        close_problem(root, "demo", pid, evidence="review:1")
        state = state_read(root, "demo")
        problem = next(p for p in state["problems"] if p["id"] == pid)
        self.assertFalse(problem["open"])
        self.assertEqual(problem["evidence"], "review:1")

    def test_module_review_evidence_is_gone(self):
        root = self.copy()
        from framework.engine import EngineError, add_problem, close_problem
        from framework.state import init_sys
        init_sys(root, "demo")
        pid = add_problem(root, "demo", "阻断", 1, "行 1 有阻断")
        # 模块级审查已退场（flow.module_rows() 恒空）：review:<停点>/<模块> 不再是
        # 可解析的证据，按"证据不存在"拒绝，不静默改写成停点级记录。
        with self.assertRaises(EngineError) as ctx:
            close_problem(root, "demo", pid, evidence="review:1/demo_mod")
        self.assertIn("关闭证据不存在", str(ctx.exception))


class RecoverUpstreamTest(RepoTest):
    def _run_tick(self, root):
        from framework.engine.stops import _tick_auto_complete
        with mock.patch("framework.engine.stops.auto_complete_check",
                        return_value=dict(_MOCK_CHECK)):
            return _tick_auto_complete(root, "demo")

    def test_phase4_does_not_recover_when_upstream_not_final(self):
        root = self.copy()
        from framework.state import init_sys, state_read, stop_row
        init_sys(root, "demo")
        _craft_recover_scene(root, "demo", upstream_final=False)
        result = self._run_tick(root)
        self.assertEqual(result["recovered"], [])
        row = stop_row(state_read(root, "demo"), 3)
        self.assertEqual(row["state"], "进行中")
        # 级联标记保留：cascaded_* 与"变更待重推"备注原样，等上游定稿后复核。
        self.assertTrue(row.get("cascaded_at"))
        self.assertTrue(row.get("cascaded_fingerprint"))
        self.assertIn("变更待重推", row.get("remark") or "")
        # 说明文案进 refused 清单，点名未定稿的上游。
        self.assertTrue(any(sid == 3 and "未定稿" in reason
                            for sid, reason in result["refused"]),
                        result["refused"])

    def test_phase4_recovers_once_upstream_final(self):
        root = self.copy()
        from framework.flow import DONE
        from framework.state import init_sys, state_read, stop_row
        init_sys(root, "demo")
        _craft_recover_scene(root, "demo", upstream_final=True)
        result = self._run_tick(root)
        self.assertIn(3, result["recovered"])
        row = stop_row(state_read(root, "demo"), 3)
        self.assertEqual(row["state"], DONE)
        self.assertEqual(row.get("cascaded_at") or "", "")
        self.assertTrue(any(event.get("action") == "复核恢复"
                            and event.get("object") == "停点 3"
                            for event in _events(root, "demo")))


class StatusDoneCountTest(RepoTest):
    def test_all_done_message_counts_from_model(self):
        root = self.copy()
        from framework.engine import status_report
        from framework.flow import DONE, stop_ids
        from framework.state import init_sys, stop_row
        init_sys(root, "demo")
        path, state = _load_state_file(root, "demo")
        for row in state["stops"]:
            row["state"] = DONE
            row["done_at"] = "2026-01-01 00:00:00"
        _save_state_file(path, state)
        text = status_report(root, "demo")
        self.assertIn("全部 %d 条停点均已完成。" % len(stop_ids()), text)
        self.assertNotIn("十二条", text)


class AdvanceInvalidTargetTest(RepoTest):
    def test_advance_misuse_raises_and_changes_nothing(self):
        root = self.copy()
        from framework.engine import ADVANCE_NARROWED, EngineError, advance
        from framework.flow import NOT_STARTED
        from framework.state import init_sys, state_read, stop_row
        init_sys(root, "demo")
        for target in ("已送审", "完成（审核通过）", "未开始"):
            with self.assertRaises(EngineError) as ctx:
                advance(root, "demo", 1, target)
            self.assertIn("tick", str(ctx.exception))
            self.assertIn(ADVANCE_NARROWED, str(ctx.exception))
        state = state_read(root, "demo")
        self.assertEqual(stop_row(state, 1)["state"], NOT_STARTED)

    def test_cli_advance_misuse_exits_one(self):
        root = self.copy()
        from framework.state import init_sys
        init_sys(root, "demo")
        proc = subprocess.run(
            [sys.executable, "script/framework.py", "advance", "demo",
             "--stop", "1", "--to", "已送审"],
            cwd=root, env=dict(os.environ, ADF_ROOT=root),
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("tick", proc.stdout + proc.stderr)

    def test_retreat_and_violation_send_still_work(self):
        root = self.copy()
        from framework.engine import EngineError, advance
        from framework.flow import RUNNING
        from framework.state import init_sys, state_read, stop_row
        init_sys(root, "demo")
        path, state = _load_state_file(root, "demo")
        stop_row(state, 1)["state"] = RUNNING
        _save_state_file(path, state)
        # 带违例送审（保留用法）缺裁决号：红线报错，不再是 narrowed 说明。
        with self.assertRaises(EngineError) as ctx:
            advance(root, "demo", 1, "已送审", allow_violation=True)
        self.assertIn("红线动作", str(ctx.exception))
        self.assertIn("--decision", str(ctx.exception))
        # 无效目标（含同态重复）一律报错；状态一个键都没动。
        with self.assertRaises(EngineError):
            advance(root, "demo", 1, "进行中")
        self.assertEqual(stop_row(state_read(root, "demo"), 1)["state"], RUNNING)


class LockRegistryConcurrencyTest(RepoTest):
    def test_concurrent_grants_do_not_lose_entries(self):
        root = self.copy()
        from framework import locks
        errors = []

        def worker(index):
            try:
                for k in range(8):
                    locks.grant(root, "member-%d-%d" % (index, k), "task-%d" % index,
                                ["dir-%d-%d/" % (index, k)])
            except Exception as exc:  # 收集进断言，不让线程静默吞错
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(index,)) for index in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        # 32 次"读-改-写"（4 线程 × 8 条互不相交的授予）全部落盘：一条都不丢。
        data, dropped = locks.load(root)
        self.assertEqual(len(data["locks"]), 32)
        for index in range(4):
            for k in range(8):
                row = locks._find(data, "member-%d-%d" % (index, k))
                self.assertIsNotNone(row, "member-%d-%d" % (index, k))
                self.assertEqual(row["paths"], ["dir-%d-%d/" % (index, k)])
        # 事务锁文件落在登记表旁边。
        self.assertTrue(os.path.isfile(locks.lock_path(root)))

    def test_grant_conflict_still_rejected_under_lock(self):
        root = self.copy()
        from framework import locks
        locks.grant(root, "alice", "任务A", ["framework/"])
        # 同路径相交。
        with self.assertRaises(locks.LockError) as ctx:
            locks.grant(root, "bob", "任务B", ["framework/"])
        self.assertIn("路径冲突", str(ctx.exception))
        # 子目录请求撞父目录持有者：overlaps 判定与左右顺序无关
        #（旧实现漏判这个方向：谁先持有父目录，子目录请求就拦不住）。
        with self.assertRaises(locks.LockError):
            locks.grant(root, "carol", "任务C", ["framework/engine/"])
        # 不相交的路径照常授予；冲突的两次授予都没有留下条目。
        locks.grant(root, "dave", "任务D", ["rules/"])
        data, _ = locks.load(root)
        self.assertEqual([row["member"] for row in data["locks"]],
                         ["alice", "dave"])


class CovWaiverRedlineTest(RepoTest):
    def _commit_directional_decision(self, root, name, did="D1-001"):
        path, state = _load_state_file(root, name)
        state.setdefault("decisions", {}).setdefault("1", []).append({
            "id": did, "kind": "方向", "content": "覆盖率阈值下调到 80%",
            "time": "2026-01-01 00:00:00",
        })
        _save_state_file(path, state)

    def test_cov_rule_waiver_requires_threshold_down_redline(self):
        root = self.copy()
        from framework.engine import EngineError, add_waiver
        from framework.state import init_sys, state_read
        init_sys(root, "demo")
        # COV 规则（覆盖率阈值下调）没有裁决号：红线 cov_threshold_down 拒绝。
        with self.assertRaises(EngineError) as ctx:
            add_waiver(root, "demo", "COV-cg_demo.basic", "coverage/cg_demo.xml", "")
        self.assertIn("cov_threshold_down", str(ctx.exception))
        # 非 COV 规则不触发这条红线（记录类豁免仍走 waive_add 的通用前提），
        # 但没有有效裁决同样被 waive_add 的 decision_exists_directional 拒绝。
        with self.assertRaises(EngineError) as ctx2:
            add_waiver(root, "demo", "tool_license", "toolchain/profiles/", "")
        self.assertNotIn("cov_threshold_down", str(ctx2.exception))
        # fingerprint 不可豁免的原逻辑不变（红线检查之前就拒绝）。
        with self.assertRaises(EngineError) as ctx3:
            add_waiver(root, "demo", "fingerprint", "任何位置", "")
        self.assertIn("fingerprint 规则不可豁免", str(ctx3.exception))
        # 引用已入库的方向类裁决后放行，豁免与事件都落库。
        self._commit_directional_decision(root, "demo")
        decision = add_waiver(root, "demo", "COV-cg_demo.basic",
                              "coverage/cg_demo.xml", "D1-001")
        self.assertEqual(decision, "D1-001")
        state = state_read(root, "demo")
        self.assertEqual(state["waivers"][0],
                         {"rule": "COV-cg_demo.basic", "where": "coverage/cg_demo.xml",
                          "decision": "D1-001"})
        self.assertTrue(any(event.get("action") == "豁免登记"
                            and event.get("object") == "COV-cg_demo.basic"
                            for event in _events(root, "demo")))


if __name__ == "__main__":
    unittest.main()
