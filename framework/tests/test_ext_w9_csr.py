# 作者：vick
# 邮箱：ykun@yk9811.com

"""CSR 标准用例族 + 登记闭环的最小验收。

① gen_ral.py --emit-csr-tests：寄存器表非空时产出 CSR 标准族用例骨架
   （hw_reset/rw/bit_bash/aliasing 每类一个 test 文件，extends 公共层具体序列类
   + TB_CSR_RUN 宏 + 排除表装载位 + 生成物标记与重生成命令）；缺省不开、
   空表不产出（与 W1 口径一致：报错、零落盘）。
② gates/vplan.py VC7：交付包寄存器表（extracts/registers.json）非空时，
   用例计划必须存在 CSR 标准族用例行（保守双条件：场景/类型列含 csr 或
   类型=寄存器标准族，且行内含标准序列类名之一）；缺失记阻断；
   寄存器表为空或未导入包时不判（防虚假退回）；豁免词/散文提及不误判；
   CSR 用例行不误伤 VC6 与既有判据（VC1–VC4）。
③ script/framework.py ral-gen 的 --emit-csr-tests 透传。

全部用临时目录副本构造，不写真实实例目录。
"""

import json
import os
import re
import shutil
import tempfile
import unittest

from framework.tests.util import RepoTest, make_handoff, write
from tools import gen_ral
from tools.gen_ral import GENERATED_MARK, CSR_SEQ_KINDS

CSR_KINDS = ("hw_reset", "rw", "bit_bash", "aliasing")

GOOD_TABLE = [
    {"name": "ctrl", "offset": "0x0", "width": 32,
     "fields": [{"name": "en", "msb": 0, "lsb": 0, "access": "RW", "reset": 0},
                {"name": "mode", "msb": 3, "lsb": 1, "access": "RW", "reset": 2}]},
    {"name": "stat", "offset": "0x4",
     "fields": [{"name": "done", "msb": 0, "lsb": 0, "access": "RO", "reset": 0}]},
]


def make_mini_sys(table):
    """最小 sys_root：input/<sys>_handoff.yaml + 交付包 extracts/registers.json。"""
    root = tempfile.mkdtemp(prefix="w9-csr-emit-")
    sys_root = os.path.join(root, "demo")
    pkg = os.path.join(sys_root, "input", "handoff", "H-demo-20260101-01")
    write(os.path.join(pkg, "extracts", "registers.json"),
          json.dumps(table, ensure_ascii=False))
    write(os.path.join(sys_root, "input", "demo_handoff.yaml"),
          "package: handoff/H-demo-20260101-01\n")
    return root, sys_root


class CsrEmitTest(unittest.TestCase):
    """验收①：--emit-csr-tests 骨架产出正反例。"""

    def _run(self, table, *extra):
        root, sys_root = make_mini_sys(table)
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        argv = ["--sys-root", sys_root, "--sys", "demo", "--dut", "demo_dut",
                "--force"] + list(extra)
        rc = gen_ral.main(argv)
        return rc, sys_root

    def test_emit_csr_tests_writes_four_skeletons(self):
        rc, sys_root = self._run(GOOD_TABLE, "--emit-csr-tests", "testbench/demo_dut/tc")
        self.assertEqual(rc, 0)
        tc_dir = os.path.join(sys_root, "testbench", "demo_dut", "tc")
        for kind in CSR_KINDS:
            path = os.path.join(tc_dir, "demo_dut_tc_csr_%s_test.sv" % kind)
            self.assertTrue(os.path.isfile(path), "缺骨架 %s" % path)
            text = open(path, encoding="utf-8").read()
            self.assertIn("class demo_dut_tc_csr_%s_test extends demo_dut_tc_base;" % kind,
                          text, "%s：类名/基类不符 tbgen 命名约定" % kind)
            self.assertIn(GENERATED_MARK, text, "%s：缺生成物标记" % kind)
            self.assertIn("--emit-csr-tests testbench/demo_dut/tc", text,
                          "%s：重生成命令缺 --emit-csr-tests" % kind)
            seq_cls = dict((k, s) for k, s, _p in CSR_SEQ_KINDS)[kind]
            self.assertIn("`TB_CSR_RUN(%s, model, excl, null)" % seq_cls,
                          text, "%s：没用公共层标准序列 + TB_CSR_RUN" % kind)
            self.assertNotIn("extends uvm_tb_csr_base_seq", text,
                             "%s：不得 extends virtual 基类" % kind)
            self.assertIn("`TB_CSR_EXCL_LOAD_LINES(excl, excl_lines);", text,
                          "%s：缺排除表装载位" % kind)
        # regmodel 两条产物照旧
        self.assertTrue(os.path.isfile(os.path.join(sys_root, "regmodel", "demo_ral_pkg.sv")))
        self.assertTrue(os.path.isfile(os.path.join(sys_root, "regmodel", "demo_regs.h")))

    def test_skeleton_structure_pairs(self):
        """骨架 SV 结构自查：class/task/function/begin-end 配对（本机无仿真器）。"""
        _rc, sys_root = self._run(GOOD_TABLE, "--emit-csr-tests", "testbench/demo_dut/tc")
        tc_dir = os.path.join(sys_root, "testbench", "demo_dut", "tc")
        for kind in CSR_KINDS:
            path = os.path.join(tc_dir, "demo_dut_tc_csr_%s_test.sv" % kind)
            src = open(path, encoding="utf-8").read()
            # 剥注释与字符串后按词配对（口径同 test_ext_w8_csr）
            src = re.sub(r"//[^\n]*", "", src)
            src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
            words = re.findall(r"[A-Za-z_]+", src)
            for open_tok, close_tok in (("class", "endclass"), ("task", "endtask"),
                                        ("function", "endfunction"), ("begin", "end")):
                self.assertEqual(words.count(open_tok), words.count(close_tok),
                                 "%s: %s/%s 不配对" % (kind, open_tok, close_tok))

    def test_no_emit_by_default(self):
        rc, sys_root = self._run(GOOD_TABLE)
        self.assertEqual(rc, 0)
        self.assertFalse(os.path.exists(os.path.join(sys_root, "testbench")),
                         "缺省不开：不得产出 CSR 用例骨架")

    def test_empty_table_emits_nothing(self):
        """寄存器表为空：整个生成按 W1 口径报错、零落盘（不产出 CSR 用例）。"""
        rc, sys_root = self._run([], "--emit-csr-tests", "testbench/demo_dut/tc")
        self.assertEqual(rc, 1)
        self.assertFalse(os.path.exists(os.path.join(sys_root, "testbench")))
        self.assertFalse(os.path.exists(os.path.join(sys_root, "regmodel")))

    def test_regen_diff_unaffected_by_csr_emit(self):
        """CSR 附带产出不得扰动 regmodel 重生成 diff（RAL6 口径仍干净）。"""
        root, sys_root = make_mini_sys(GOOD_TABLE)
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        self.assertEqual(gen_ral.generate(sys_root, "demo", "demo_dut",
                                          emit_csr_dir="testbench/demo_dut/tc"),
                         os.path.join(sys_root, "regmodel", "demo_ral_pkg.sv"))
        self.assertEqual(gen_ral.regen_diff(sys_root, "demo"), [])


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


def low_row(vp="VP-DEMO-002"):
    return ("| CASE-DEMO-002 | %s | 配置读写 | directed | 默认配置 | — | scb | "
            "cg_demo.cfg | P1 | 1 seed | 未开始 |" % vp)


def csr_row(vp="VP-DEMO-002"):
    """推荐写法：类型用合法的 directed（寄存器标准族是定向标准检查），场景列标 csr，
    判据含标准序列类名（VC7 保守双条件）。"""
    return ("| CASE-DEMO-003 | %s | CSR 标准族寄存器检查（hw_reset/rw/bit_bash/aliasing） | "
            "directed | 默认配置 | — | scb:uvm_tb_csr_rw_seq 写读回比对镜像 | "
            "cg_demo.cfg | P0 | 1 seed | 未开始 |" % vp)


class Vc7Test(RepoTest):
    def _base(self, registers):
        root = self.copy()
        from framework.state import init_sys
        init_sys(root, "demo")
        make_handoff(root, "demo")
        write(os.path.join(root, "demo", "input", "handoff", "H-demo-20260101-01",
                           "extracts", "registers.json"), json.dumps(registers))
        base = os.path.join(root, "demo")
        write(os.path.join(base, "vplan_doc", "demo_vplan.md"), VPLAN)
        return base

    def _scan_case(self, base):
        from framework.gates import vplan as vplan_gate
        return vplan_gate.scan(None, "demo", {"id": 3}, {}, base)

    # —— 正反例 ——

    def test_vc7_blocks_when_registers_present_without_csr_row(self):
        base = self._base(GOOD_TABLE)
        write(os.path.join(base, "vplan_doc", "demo_case_plan.md"),
              case_plan([happy_row(), low_row()]))
        hit = [f for f in blocking(self._scan_case(base)) if f.get("rule") == "VC7"]
        self.assertTrue(hit, "寄存器表非空而用例计划无 CSR 标准族用例行必须记 VC7")
        self.assertIn("2 个寄存器", hit[0]["detail"])
        self.assertIn("uvm_tb_csr_rw_seq", hit[0]["detail"], "报错要给出判据口径")

    def test_vc7_passes_with_csr_family_row(self):
        base = self._base(GOOD_TABLE)
        write(os.path.join(base, "vplan_doc", "demo_case_plan.md"),
              case_plan([happy_row(), low_row(), csr_row()]))
        findings = self._scan_case(base)
        self.assertEqual([f for f in findings if f.get("rule") == "VC7"], [])
        # CSR 行本身不得引入既有判据的违例（类型合法、种子/判据/bin 齐）
        for rule in ("VC1", "VC2", "VC3", "VC4"):
            self.assertFalse(blocking([f for f in findings if f.get("rule") == rule]),
                             "CSR 用例行误触 %s：%s" % (rule, findings))

    def test_vc7_requires_seq_class_name_not_csr_word_alone(self):
        """保守双条件：只写 csr 字样、不带标准序列类名的行不算。"""
        base = self._base(GOOD_TABLE)
        row = csr_row().replace("scb:uvm_tb_csr_rw_seq 写读回比对镜像", "scb")
        write(os.path.join(base, "vplan_doc", "demo_case_plan.md"),
              case_plan([happy_row(), low_row(), row]))
        hit = [f for f in blocking(self._scan_case(base)) if f.get("rule") == "VC7"]
        self.assertTrue(hit, "缺标准序列类名不得豁免 VC7")

    def test_vc7_requires_csr_mark_not_seq_name_alone(self):
        """反方向：行里有标准序列类名但场景/类型列不含 csr 也不算（散文/复用行防误豁免）。"""
        base = self._base(GOOD_TABLE)
        row = ("| CASE-DEMO-003 | VP-DEMO-002 | 复用公共序列做写读 | directed | 默认配置 | — | "
               "scb:uvm_tb_csr_rw_seq | cg_demo.cfg | P0 | 1 seed | 未开始 |")
        write(os.path.join(base, "vplan_doc", "demo_case_plan.md"),
              case_plan([happy_row(), low_row(), row]))
        hit = [f for f in blocking(self._scan_case(base)) if f.get("rule") == "VC7"]
        self.assertTrue(hit, "场景/类型列不含 csr 不得豁免 VC7")

    def test_vc7_ignores_prose_and_exempt_mentions(self):
        """豁免小节/正文提到 csr 与序列类名不得豁免（只扫用例表数据行）。"""
        base = self._base(GOOD_TABLE)
        plan = case_plan([happy_row(), low_row()])
        plan += ("## 6. 豁免\n\n"
                 "uvm_tb_csr_hw_reset_seq 复位检查豁免（D-2026-001，寄存器无独立复位域）；\n"
                 "其余 csr 标准序列是否豁免见 D 号登记。\n")
        write(os.path.join(base, "vplan_doc", "demo_case_plan.md"), plan)
        hit = [f for f in blocking(self._scan_case(base)) if f.get("rule") == "VC7"]
        self.assertTrue(hit, "豁免小节的 csr 字样不得豁免 VC7")

    def test_vc7_kind_marker_register_standard_family(self):
        """类型=寄存器标准族 也是认可标记（行级判定单测；VC4 口径见回报说明）。"""
        from framework.gates import vplan as vplan_gate
        headers = CASE_HEADER.split("|")  # 与 markdown 行同法切分（含首尾空胞）
        row = csr_row().split("|")
        row[4] = " 寄存器标准族 "  # “类型”列
        self.assertTrue(vplan_gate._has_csr_family_row(headers, [row]))

    # —— 不判的情形（防虚假退回） ——

    def test_vc7_skipped_when_registers_empty(self):
        base = self._base([])
        write(os.path.join(base, "vplan_doc", "demo_case_plan.md"),
              case_plan([happy_row(), low_row()]))
        self.assertEqual([f for f in self._scan_case(base) if f.get("rule") == "VC7"], [],
                         "寄存器表为空（无寄存器登记）不判 VC7")

    def test_vc7_skipped_without_handoff(self):
        root = self.copy()
        from framework.state import init_sys
        init_sys(root, "demo")
        base = os.path.join(root, "demo")
        write(os.path.join(base, "vplan_doc", "demo_vplan.md"), VPLAN)
        write(os.path.join(base, "vplan_doc", "demo_case_plan.md"),
              case_plan([happy_row(), low_row()]))
        self.assertEqual([f for f in self._scan_case(base) if f.get("rule") == "VC7"], [],
                         "未导入交付包不判 VC7（HD0 自己报）")

    # —— 不误伤 ——

    def test_vc7_does_not_disturb_vc6_or_existing_rules(self):
        """CSR 用例行在场时：VC6 高风险三视角口径不变（最终口径），既有判据不新增违例。"""
        from framework.gates import vplan as vplan_gate
        base = self._base(GOOD_TABLE)
        write(os.path.join(base, "vplan_doc", "demo_case_plan.md"),
              case_plan([happy_row(), low_row(), csr_row()]))
        findings = vplan_gate.final_case_findings(base, "demo", {})
        vc6 = [f for f in findings if f.get("rule") == "VC6"]
        self.assertTrue(vc6 and "VP-DEMO-001" in vc6[0]["detail"],
                        "CSR 行不构成压力/长随机视角，VC6 照报")
        self.assertFalse(blocking([f for f in self._scan_case(base) if f.get("rule") == "VP5"]),
                         "CSR 行的措辞不得引发 VP5 误报")


class CliPassthroughTest(unittest.TestCase):
    """验收③：script/framework.py ral-gen 的 --emit-csr-tests 透传。"""

    def test_ral_gen_forwards_emit_csr_tests(self):
        import argparse
        import importlib.util
        from framework.tests import util as test_util
        spec = importlib.util.spec_from_file_location(
            "framework_w9_cli_entry",
            os.path.join(test_util.checkout_root(), "script", "framework.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        captured = {}

        def fake_main(argv):
            captured["argv"] = argv
            return 0

        from tools import gen_ral
        original = gen_ral.main
        gen_ral.main = fake_main
        try:
            args = argparse.Namespace(sys="demo", dut="demo_dut", bus_item="",
                                      base_addr="", emit_csr_tests="testbench/demo_dut/tc",
                                      force=False)
            rc = module.cmd_ral_gen(args)
        finally:
            gen_ral.main = original
        self.assertEqual(rc, 0)
        self.assertIn("--emit-csr-tests", captured["argv"])
        self.assertEqual(captured["argv"][captured["argv"].index("--emit-csr-tests") + 1],
                         "testbench/demo_dut/tc")

    def test_ral_gen_omits_emit_csr_tests_by_default(self):
        import argparse
        import importlib.util
        from framework.tests import util as test_util
        spec = importlib.util.spec_from_file_location(
            "framework_w9_cli_entry2",
            os.path.join(test_util.checkout_root(), "script", "framework.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        captured = {}

        def fake_main(argv):
            captured["argv"] = argv
            return 0

        from tools import gen_ral
        original = gen_ral.main
        gen_ral.main = fake_main
        try:
            args = argparse.Namespace(sys="demo", dut="demo_dut", bus_item="",
                                      base_addr="", emit_csr_tests="", force=False)
            module.cmd_ral_gen(args)
        finally:
            gen_ral.main = original
        self.assertNotIn("--emit-csr-tests", captured["argv"], "缺省不透传（不开）")


if __name__ == "__main__":
    unittest.main()
