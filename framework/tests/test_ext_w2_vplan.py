# 作者：vick
# 邮箱：ykun@yk9811.com

"""vplan/trace 闸门语义补强回归测试。

① VC6：高风险功能点缺"压力/长随机"视角（VC5 边界/异常口径不变）；
② S8：docs 闸门必填章节"存在且非占位"（TODO/TBD/待补/待填 或 表格无数据行）；
③ VP5：交付包 extracts（ports.json/registers.json）与 vplan/追溯矩阵引用的
   端口/寄存器名一致性 diff（引用不存在 / 漏引新增）。

全部用临时目录副本构造假实例，不写真实实例目录。
"""

import json
import os
import unittest

from framework.tests.util import RepoTest, make_handoff, write


def blocking(findings):
    """level != hint 的发现（与引擎的阻断口径一致）。"""
    return [item for item in findings if item.get("level") != "hint"]


VPLAN = """# demo 验证计划

## 2. 验证范围与不验证范围

- 验证：基本运算、配置读写。
- 范围外：子系统级互联（由系统级验证覆盖）。

## 3. 功能点清单

| VP-ID | 功能点 | 来源 | 模块 | 风险 | 验证引擎 | 通过准则 | 覆盖 bin |
|-------|--------|------|------|------|----------|----------|----------|
| VP-DEMO-001 | 复位后基本运算正确 | A001 | demo_dut | 高 | scb | scb:CK-001 | cg_demo.basic |
| VP-DEMO-002 | 配置寄存器读写 | A001 | demo_dut | 低 | scb | scb:CK-002 | cg_demo.cfg |

## 4. 风险与验证引擎

- 高风险功能点用定向 + 压力/长随机；低风险定向冒烟。

## 5. 输入追溯

- VP-DEMO-001 ← A001；VP-DEMO-002 ← A001。
"""

CASE_HEADER = ("| CASE-ID | 功能点 | 场景 | 类型 | 配置 | 约束 ID | 判据 | 覆盖 bin | "
               "优先级 | 种子策略 | 状态 |")
CASE_SEP = "|" + "---|" * 11


def case_plan(rows):
    lines = [
        "# demo 用例规划", "",
        "## 2. 用例编号规则", "",
        "`CASE-<MOD>-NNN`，一个测试点一用例。", "",
        "## 3. 用例规划", "",
        CASE_HEADER, CASE_SEP,
    ]
    lines.extend(rows)
    lines += [
        "", "## 4. 边界与异常", "",
        "边界与异常场景见用例规划表。", "",
        "## 5. 追溯矩阵", "",
        "由脚本生成，见 `vplan_doc/demo_trace_matrix.md`。", "",
    ]
    return "\n".join(lines) + "\n"


def happy_row(vp="VP-DEMO-001"):
    return ("| CASE-DEMO-001 | %s | 基本运算 | directed | 默认配置 | — | scb | "
            "cg_demo.basic | P0 | 1 seed | 未开始 |" % vp)


def stress_row(vp="VP-DEMO-001", scene="压力：连续 10 万次长随机运算"):
    return ("| CASE-DEMO-002 | %s | %s | random | 默认配置 | R001 | scb | "
            "cg_demo.stress | P0 | 长随机 1 seed | 未开始 |" % (vp, scene))


class ExtW2VplanTest(RepoTest):
    def _base(self):
        root = self.copy()
        from framework.state import init_sys
        init_sys(root, "demo")
        return root, os.path.join(root, "demo")

    def _scan_vplan(self, base):
        from framework.gates import vplan as vplan_gate
        # 行 2（VPLAN：功能、清单与约束）——vplan 闸门的语义停点。
        return vplan_gate.scan(None, "demo", {"id": 2}, {}, base)

    def _scan_case(self, base):
        from framework.gates import vplan as vplan_gate
        return vplan_gate.scan(None, "demo", {"id": 3}, {}, base)

    # —— ① VC6：高风险功能点三视角（最终准出判据，V16/signoff 核；V3 不挡 backlog）——

    def _final_case(self, base):
        from framework.gates import vplan as vplan_gate
        return vplan_gate.final_case_findings(base, "demo", {})

    def test_vc6_high_risk_without_stress_blocks(self):
        root, base = self._base()
        write(os.path.join(base, "vplan_doc", "demo_vplan.md"), VPLAN)
        write(os.path.join(base, "vplan_doc", "demo_case_plan.md"),
              case_plan([happy_row(), happy_row("VP-DEMO-002")]))
        hit = [f for f in self._final_case(base) if f.get("rule") == "VC6"]
        self.assertTrue(hit, "高风险功能点缺压力/长随机视角必须记 VC6")
        self.assertIn("VP-DEMO-001", hit[0]["detail"])
        self.assertNotIn("VP-DEMO-002", hit[0]["detail"], "低风险功能点不受 VC6 约束")
        # V3（基础基线口径）不再因缺压力/长随机视角阻断。
        self.assertEqual([f for f in self._scan_case(base) if f.get("rule") == "VC6"], [])

    def test_vc6_passes_with_stress_and_long_random_marks(self):
        root, base = self._base()
        write(os.path.join(base, "vplan_doc", "demo_vplan.md"), VPLAN)
        for scene in ("压力：连续 10 万次运算", "长随机回归 24 小时",
                      "stress run with long random"):
            write(os.path.join(base, "vplan_doc", "demo_case_plan.md"),
                  case_plan([happy_row(), stress_row(scene=scene)]))
            hit = [f for f in self._final_case(base) if f.get("rule") == "VC6"]
            self.assertFalse(hit, "场景列标注 %s 应认定压力/长随机视角：%s" % (scene, hit))

    def test_vc6_not_fooled_by_unrelated_low_risk_stress(self):
        root, base = self._base()
        write(os.path.join(base, "vplan_doc", "demo_vplan.md"), VPLAN)
        # 压力行挂在低风险 VP-DEMO-002 上，高风险 VP-DEMO-001 仍缺视角
        write(os.path.join(base, "vplan_doc", "demo_case_plan.md"),
              case_plan([happy_row(), stress_row(vp="VP-DEMO-002")]))
        hit = [f for f in self._final_case(base) if f.get("rule") == "VC6"]
        self.assertTrue(hit and "VP-DEMO-001" in hit[0]["detail"], hit)

    # —— ② S8：必填章节存在且非占位 ——

    def test_s8_placeholder_text_in_required_chapter(self):
        from framework.gates import docs as docs_gate
        root, base = self._base()
        rel = "vplan_doc/demo_vplan.md"
        text = VPLAN.replace("- 高风险功能点用定向 + 压力/长随机；低风险定向冒烟。",
                             "TODO：待补。")
        write(os.path.join(base, rel), text)
        findings = docs_gate.check_chapter_placeholder(text, rel, 2)
        hit = [f for f in findings if f.get("rule") == "S8"]
        self.assertTrue(hit, findings)
        self.assertIn("风险与验证引擎", hit[0]["detail"], "报错信息要给出章节名")
        self.assertIn(rel, hit[0]["detail"], "报错信息要给出章节路径（文档相对路径）")

    def test_s8_table_without_data_rows(self):
        from framework.gates import docs as docs_gate
        root, base = self._base()
        rel = "vplan_doc/demo_vplan.md"
        text = VPLAN.replace(
            "| VP-DEMO-001 | 复位后基本运算正确 | A001 | demo_dut | 高 | scb | scb:CK-001 | cg_demo.basic |\n"
            "| VP-DEMO-002 | 配置寄存器读写 | A001 | demo_dut | 低 | scb | scb:CK-002 | cg_demo.cfg |\n",
            "")
        write(os.path.join(base, rel), text)
        findings = docs_gate.check_chapter_placeholder(text, rel, 2)
        hit = [f for f in findings if f.get("rule") == "S8"]
        self.assertTrue(hit, "必填章节只有表头、没有数据行要记 S8")
        self.assertIn("功能点清单", hit[0]["detail"])
        self.assertIn("没有数据行", hit[0]["detail"])

    def test_s8_filled_document_passes(self):
        from framework.gates import docs as docs_gate
        root, base = self._base()
        rel = "vplan_doc/demo_vplan.md"
        write(os.path.join(base, rel), VPLAN)
        self.assertEqual([f for f in docs_gate.check_chapter_placeholder(VPLAN, rel, 1)
                          if f.get("rule") == "S8"], [])
        findings = docs_gate.check_chapters(VPLAN, rel, 1)
        self.assertEqual([f for f in findings if f.get("rule") == "S8"], [],
                         "check_chapters 集成后 S8 不应误报：%s" % findings)

    def test_s8_not_applied_to_unexpected_chapters(self):
        from framework.gates import docs as docs_gate
        # 章节模型之外的文档（无匹配条目）不做 S8 判定
        rel = "misc/notes.md"
        text = "# 笔记\n\n## 2. 草稿\n\nTODO：待补。\n"
        self.assertEqual(docs_gate.check_chapter_placeholder(text, rel, 1), [])

    # —— ③ VP5：规格一致性 diff ——

    def _pkg_extracts(self, root):
        return os.path.join(root, "demo", "input", "handoff", "H-demo-20260101-01",
                            "extracts")

    def _handoff(self, root, ports, registers):
        make_handoff(root, "demo")
        extracts = self._pkg_extracts(root)
        write(os.path.join(extracts, "ports.json"), json.dumps(ports))
        write(os.path.join(extracts, "registers.json"), json.dumps(registers))

    def test_vp5_reference_to_unknown_name_blocks(self):
        root, base = self._base()
        self._handoff(root, [{"name": "clk"}, {"name": "rst_n"}], [])
        text = VPLAN.replace("- VP-DEMO-001 ← A001；VP-DEMO-002 ← A001。",
                             "- VP-DEMO-001 ← A001；使能走 `clk_a`。")
        write(os.path.join(base, "vplan_doc", "demo_vplan.md"), text)
        hit = [f for f in blocking(self._scan_vplan(base)) if f.get("rule") == "VP5"]
        self.assertTrue(hit, "引用交付包不存在的端口/寄存器名必须记 VP5")
        self.assertIn("clk_a", hit[0]["detail"])

    def test_vp5_module_and_dut_names_allowed(self):
        root, base = self._base()
        self._handoff(root, [{"name": "clk"}, {"name": "rst_n"}], [])
        text = VPLAN.replace("- VP-DEMO-001 ← A001；VP-DEMO-002 ← A001。",
                             "- DUT 顶层为 `demo_dut`，子系统 `demo`。")
        write(os.path.join(base, "vplan_doc", "demo_vplan.md"), text)
        hit = [f for f in blocking(self._scan_vplan(base)) if f.get("rule") == "VP5"]
        self.assertFalse(hit, "模块/DUT/子系统名不参与 VP5 判定：%s" % hit)

    def test_vp5_missing_new_name_blocks(self):
        root, base = self._base()
        self._handoff(root, [{"name": "clk"}, {"name": "rst_n"}],
                      [{"name": "cfg_bus", "fields": [{"name": "enable"}]}])
        # vplan 只引用 clk（端口部分引用）：rst_n 漏引要报（阻断）；
        # 寄存器一个都没引用 → 只记 hint（不阻断），但 cfg_bus 要在发现里可见
        text = VPLAN.replace("- VP-DEMO-001 ← A001；VP-DEMO-002 ← A001。",
                             "- VP-DEMO-001 ← A001；时钟为 `clk`。")
        write(os.path.join(base, "vplan_doc", "demo_vplan.md"), text)
        all_vp5 = [f for f in self._scan_vplan(base) if f.get("rule") == "VP5"]
        details = "；".join(f.get("detail", "") for f in all_vp5)
        self.assertIn("rst_n", details, "换包新增端口漏引要报")
        self.assertIn("cfg_bus", details, "未引用的寄存器名要在发现里可见")
        hit = [f for f in blocking(all_vp5) if "rst_n" in f.get("detail", "")]
        self.assertTrue(hit, "端口部分引用漏引 rst_n 必须阻断")
        self.assertTrue(all(f.get("level") == "hint" for f in all_vp5
                            if "cfg_bus" in f.get("detail", "")),
                        "寄存器零引用只记 hint，不阻断")

    def test_vp5_all_names_unreferenced_is_hint_only(self):
        root, base = self._base()
        self._handoff(root, [{"name": "clk"}, {"name": "rst_n"}], [])
        write(os.path.join(base, "vplan_doc", "demo_vplan.md"), VPLAN)
        findings = [f for f in self._scan_vplan(base) if f.get("rule") == "VP5"]
        self.assertTrue(findings and all(f.get("level") == "hint" for f in findings),
                        "完全未引用时不阻断，只记 hint：%s" % findings)
        self.assertFalse(blocking(findings))

    def test_vp5_covers_case_plan_and_trace_matrix_at_stop3(self):
        root, base = self._base()
        self._handoff(root, [{"name": "clk"}], [])
        write(os.path.join(base, "vplan_doc", "demo_vplan.md"), VPLAN)
        write(os.path.join(base, "vplan_doc", "demo_case_plan.md"),
              case_plan([happy_row(), stress_row()]))
        # 追溯矩阵引用了不存在的端口名
        matrix = ("# demo 功能点追溯矩阵\n\n"
                  "## 2. 统计口径\n\n行 = 功能点。\n\n"
                  "## 3. 追溯矩阵\n\n"
                  "| 功能点 | 来源 | 用例 | 覆盖 bin | 最近结果 | 状态 | 断点 |\n"
                  "|---|---|---|---|---|---|---|\n"
                  "| VP-DEMO-001 | A001 | CASE-DEMO-001、CASE-DEMO-002 | cg_demo.basic | "
                  "未回归 | 闭合 | — |\n\n"
                  "## 4. 缺口清单\n\n无缺口。\n\n## 5. 豁免\n\n无豁免。\n")
        write(os.path.join(base, "vplan_doc", "demo_trace_matrix.md"), matrix)
        self.assertEqual([f for f in blocking(self._scan_case(base))
                          if f.get("rule") == "VP5"], [])
        bad = matrix.replace("cg_demo.basic", "`clk_a` 采样")
        write(os.path.join(base, "vplan_doc", "demo_trace_matrix.md"), bad)
        hit = [f for f in blocking(self._scan_case(base)) if f.get("rule") == "VP5"]
        self.assertTrue(hit and "clk_a" in hit[0]["detail"],
                        "停点 3 的 VP5 要覆盖追溯矩阵里的引用")

    def test_vp5_ignores_generated_artifact_header(self):
        # G1 要求生成物带"生成物，请勿手改"标记与重生成命令行，头部反引号里的
        # 框架词汇（TraceMatrix、命令行）不是端口/寄存器引用，VP5 不得误报。
        root, base = self._base()
        self._handoff(root, [{"name": "clk"}, {"name": "rst_n"}], [])
        write(os.path.join(base, "vplan_doc", "demo_vplan.md"), VPLAN)
        matrix = ("# demo 功能点追溯矩阵\n\n"
                  "> **生成物，请勿手改**：由 `TraceMatrix` 从验证计划渲染。\n"
                  "> 重生成：`python3 script/framework.py trace demo --write`\n\n"
                  "## 3. 追溯矩阵\n\n"
                  "| 功能点 | 来源 | 用例 | 覆盖 bin | 最近结果 | 状态 | 断点 |\n"
                  "|---|---|---|---|---|---|---|\n"
                  "| VP-DEMO-001 | A001 | CASE-DEMO-001 | cg_demo.basic | 未回归 | 闭合 | — |\n")
        write(os.path.join(base, "vplan_doc", "demo_trace_matrix.md"), matrix)
        self.assertEqual([f for f in blocking(self._scan_case(base))
                          if f.get("rule") == "VP5"], [])

    def test_vp5_skipped_without_handoff(self):
        root, base = self._base()
        write(os.path.join(base, "vplan_doc", "demo_vplan.md"), VPLAN)
        # 未导入交付包：VP5 跳过（HD0 自己报），不产生 VP5 发现
        self.assertEqual([f for f in self._scan_vplan(base) if f.get("rule") == "VP5"], [])


if __name__ == "__main__":
    unittest.main()
