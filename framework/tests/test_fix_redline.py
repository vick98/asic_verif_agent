# 作者：vick
# 邮箱：ykun@yk9811.com

"""红线修复回归：裁决撤回/改写的红线校验（H1）与 mark 来源核验（H2）。

动作策略表（framework/flow_model.yaml 的 actions:）把"方向/数值裁决的入库、改写、
撤回"定为 redline（decision_directional），红线永不自动。本文件锁两条修复：

- H1：withdraw_decision / override_decision 路由过动作表 decision_directional 的
  class:redline 统一规则——方向/数值类必须带本次新问题点选或经验证的 mark，
  旧 D 号只标识操作对象；记录类按轻量口径放行。
- H2：mark 来源（mark:<文件>:<行>）入库前经引擎核验，必须真指向实例产物文档里
  一行亲笔标记（`mark:` / `@@`），伪造来源一律拒。

测试全程直调引擎函数，只读写 RepoTest 复制出来的临时实例，不碰本仓状态。
"""

import os
import unittest

from framework.tests.util import RepoTest, write


class FixRedlineTest(RepoTest):
    def instance(self):
        root = self.copy()
        from framework.state import init_sys
        init_sys(root, "demo")
        return root

    def commit_directional(self, root):
        """登记待裁决问题并点选入库一条方向类裁决（正常红线通道）。"""
        from framework.engine import add_problem, commit_decision
        pid = add_problem(root, "demo", "待裁决", 1, "随机约束权重怎么归一", options="A|B")
        return commit_decision(root, "demo", kind="方向", from_problem=pid, pick="A", stop=1)

    def commit_record(self, root, content):
        from framework.engine import commit_decision
        return commit_decision(root, "demo", kind="记录", content=content, stop=1)

    def decision_rows(self, root):
        from framework.state import load_state
        state = load_state(root, "demo")
        return {row["id"]: row for rows in state["decisions"].values() for row in rows}

    # ---------- H1：撤回/改写走红线 ----------

    def test_01_withdraw_directional_rejects_sourceless_authorization(self):
        """①方向类裁决的程序化撤回不再"无校验放行"：撤回授权必须有人类来源。

        无来源的程序化撤回在引擎边界被拒；同时锁 decision 引用的有效性判据：
        引用已撤回裁决的授权同样被拒。
        """
        root = self.instance()
        self.commit_directional(root)
        from framework.engine import EngineError, withdraw_decision
        from framework.engine.runtime import _require_action
        from framework.state import load_state
        with self.assertRaises(EngineError) as caught:
            _require_action("decision_directional", {"state": load_state(root, "demo")})
        self.assertIn("红线", str(caught.exception))
        # decision 引用不是橡皮图章：引用一条已撤回的裁决不算有效授权。
        d_rec = self.commit_record(root, "记录：临时占位")
        withdraw_decision(root, "demo", d_rec)
        with self.assertRaises(EngineError):
            _require_action("decision_directional",
                            {"state": load_state(root, "demo"), "decision": d_rec})

    def test_02_record_kind_withdraw_override_allowed(self):
        """②记录类撤回/改写放行：动作表 decision_record 是 auto，不追红线。

        记录类撤回在动作表未列（decision_record 只写"入库、改写"），按记录类
        轻量口径处理，不要求人类来源。
        """
        root = self.instance()
        d1 = self.commit_record(root, "记录：本次走查覆盖行 1 全部章节")
        d2 = self.commit_record(root, "记录：抽取脚本版本登记 v2")
        from framework.engine import override_decision, withdraw_decision
        self.assertEqual(withdraw_decision(root, "demo", d1), d1)
        self.assertEqual(
            override_decision(root, "demo", d2, "记录：抽取脚本版本登记 v3"), d2)
        rows = self.decision_rows(root)
        self.assertTrue(rows[d1]["withdrawn"])
        self.assertEqual(rows[d2]["content"], "记录：抽取脚本版本登记 v3")
        self.assertEqual(rows[d2]["history"][0]["content"], "记录：抽取脚本版本登记 v2")

    def test_03_withdraw_override_directional_requires_new_source(self):
        """方向类改写/撤回各需要一次新的点选，旧 D 号只标识操作对象。"""
        root = self.instance()
        did = self.commit_directional(root)
        from framework.engine import add_problem, override_decision, withdraw_decision
        pid = add_problem(root, "demo", "待裁决", 1, "是否改写权重归一方式", options="改写|保持")
        self.assertEqual(override_decision(
            root, "demo", did, "改写：权重改按用例优先级归一",
            from_problem=pid, pick="改写"), did)
        rows = self.decision_rows(root)
        self.assertEqual(rows[did]["content"], "改写：权重改按用例优先级归一")
        self.assertEqual(rows[did]["history"][0]["content"], "随机约束权重怎么归一：A")
        pid = add_problem(root, "demo", "待裁决", 1, "是否撤回该裁决", options="撤回|保留")
        self.assertEqual(withdraw_decision(
            root, "demo", did, from_problem=pid, pick="撤回"), did)
        rows = self.decision_rows(root)
        self.assertTrue(rows[did]["withdrawn"])

    def test_04_commit_forged_mark_source_rejected(self):
        """④伪造 mark 来源（文件不存在/越界/缺行号/越界行/非标记行）入库被拒。"""
        root = self.instance()
        # 实例里放一份真文档，供"行号越界"与"非标记行"两种变体指认。
        write(os.path.join(root, "demo", "vplan_doc", "walkthrough.md"),
              "# 走查记录\n\n普通行，没有标记前缀。\n")
        from framework.engine import EngineError, commit_decision
        for source in (
                "mark:不存在:1",                    # 文件不存在
                "mark:../outside.md:1",             # 越出实例目录（防穿越）
                "mark:/etc/passwd:1",               # 绝对路径越出实例目录
                "mark:vplan_doc/walkthrough.md",    # 缺行号，格式不对
                "mark:vplan_doc/walkthrough.md:99",  # 行号超出文件范围
                "mark:vplan_doc/walkthrough.md:3"):  # 该行不是走查标记
            with self.assertRaises(EngineError, msg=source):
                commit_decision(root, "demo", content="统一 16 位定点",
                                kind="方向", source=source, stop=1)
        self.assertEqual(self.decision_rows(root), {})

    def test_05_commit_real_mark_source_passes(self):
        """⑤实例产物文档里的真实标记行：来源核验通过，方向类入库放行。"""
        root = self.instance()
        write(os.path.join(root, "demo", "vplan_doc", "walkthrough.md"),
              "\n".join([
                  "# 走查标记",
                  "",
                  "mark: 随机约束权重按功能点归一",
                  "",
                  "@@ 定点位宽取 <16,4,RNE>",
                  "",
              ]) + "\n")
        from framework.engine import commit_decision
        source = "mark:vplan_doc/walkthrough.md:3"
        did = commit_decision(root, "demo", content="随机约束权重按功能点归一",
                              kind="方向", source=source, stop=1)
        rows = self.decision_rows(root)
        self.assertEqual(rows[did]["source"], source)
        self.assertEqual(rows[did]["kind"], "方向")
        # marks --harvest 走同一条链路：已入库的标记不再重复收割，@@ 行照常入库。
        from framework.marks import harvest_marks
        out = harvest_marks(root, "demo", "数值", 1)
        self.assertEqual(len(out), 1)
        rows = self.decision_rows(root)
        self.assertEqual(rows[out[0][0]]["source"], "mark:vplan_doc/walkthrough.md:5")
        self.assertEqual(rows[out[0][0]]["content"], "定点位宽取 <16,4,RNE>")

    def test_06_override_upgrade_record_to_directional_rejected(self):
        """附加：记录类升格成方向/数值按最终类别判定，红线咬合——记录条目自引无效。

        `override --kind 方向/数值` 把记录类条目变成会级联的方向/数值裁决，本质是
        方向类入库的暗道；被操作条目本身是记录类、自引不构成有效授权，须走新问题
        点选入库（红线永不自动）。
        """
        root = self.instance()
        did = self.commit_record(root, "记录：位宽待定，先登记占位")
        from framework.engine import EngineError, override_decision
        with self.assertRaises(EngineError) as caught:
            override_decision(root, "demo", did, "数值：位宽定为 16 位", kind="数值")
        self.assertIn("红线", str(caught.exception))
        rows = self.decision_rows(root)
        self.assertEqual(rows[did]["kind"], "记录")
        self.assertEqual(rows[did]["content"], "记录：位宽待定，先登记占位")
        self.assertNotIn("history", rows[did])


if __name__ == "__main__":
    unittest.main()
