# 作者：vick
# 邮箱：ykun@yk9811.com

"""W1 · gen_ral 生成器即校验器 + 一源多输出（C 头文件）的最小验收。

覆盖：结构化输入解析、四类校验负例（重叠/越界/地址冲突/非法 access）、
C 头文件生成、重生成 diff（RAL6）与 gates/ral.py 联动。
"""

import json
import os
import unittest

from framework.tests.util import RepoTest, make_handoff, write
from tools import gen_ral
from tools.gen_ral import (
    RalError,
    build_c_header,
    build_registers,
    generate,
    regen_diff,
    validate_registers,
)

# 结构化字段条目形态（推荐）：[{name, msb, lsb, access, reset}]
GOOD_TABLE = [
    {"name": "ctrl", "offset": "0x0", "width": 32,
     "fields": [{"name": "en", "msb": 0, "lsb": 0, "access": "RW", "reset": 0},
                {"name": "mode", "msb": 3, "lsb": 1, "access": "R/W", "reset": 2}]},
    {"name": "stat", "offset": "0x4",
     "fields": [{"name": "done", "msb": 0, "lsb": 0, "access": "RO", "reset": 0}]},
]


def write_registers(root, name, table):
    pkg = os.path.join(root, name, "input", "handoff", "H-demo-20260101-01")
    write(os.path.join(pkg, "extracts", "registers.json"),
          json.dumps(table, ensure_ascii=False))


def make_sys(root, name="demo", table=None):
    """造一个最小验证实例：init + 交付包 + 寄存器表 + ral 规格。"""
    from framework.state import init_sys
    init_sys(root, name)
    make_handoff(root, name)
    write_registers(root, name, GOOD_TABLE if table is None else table)
    write(os.path.join(root, name, "env_doc", "%s_ral_spec.md" % name),
          "# %s 寄存器模型规格\n\n"
          "## 2. 地址映射与寄存器清单\n\n见交付包 registers.json。\n\n"
          "## 6. predictor 与 adapter\n\n连接顺序见生成物注释。\n\n"
          "## 7. 未映射地址\n\n未映射地址访问按报错检查处理。\n" % name)
    return os.path.join(root, name)


class StructuredInputTest(unittest.TestCase):
    def test_structured_fields_parsed_exactly(self):
        """结构化条目：name/msb/lsb/access/reset 全按条目取值，不再正则猜。"""
        regs, warnings = build_registers(GOOD_TABLE, "demo")
        self.assertEqual(warnings, [])
        ctrl = regs[0]
        self.assertEqual(ctrl["name"], "ctrl")
        self.assertEqual(ctrl["width"], 32)
        self.assertEqual(ctrl["fields"], [
            {"name": "en", "msb": 0, "lsb": 0, "access": "RW", "reset": 0},
            {"name": "mode", "msb": 3, "lsb": 1, "access": "RW", "reset": 2},
        ])
        self.assertEqual(regs[1]["fields"], [
            {"name": "done", "msb": 0, "lsb": 0, "access": "RO", "reset": 0}])

    def test_structured_bits_range_accepted(self):
        """结构化条目也接受 bits 范围写法（"3:1"），缺省 access/reset 继承寄存器级。"""
        table = [{"name": "ctrl", "offset": "0x0", "access": "RW", "reset": 5,
                  "fields": [{"name": "mode", "bits": "3:1"}]}]
        regs, _ = build_registers(table, "demo")
        self.assertEqual(regs[0]["fields"][0],
                         {"name": "mode", "msb": 3, "lsb": 1, "access": "RW", "reset": 5})

    def test_free_text_still_works_with_reminder(self):
        """自由文本兼容保留，但解析时打「建议结构化」提醒。"""
        table = [{"name": "ctrl", "offset": "0x0",
                  "fields": "en[0] / mode[3:1]:RW:2"}]
        regs, warnings = build_registers(table, "demo")
        self.assertEqual(len(regs[0]["fields"]), 2)
        self.assertEqual(regs[0]["fields"][0]["name"], "en")
        self.assertEqual(regs[0]["fields"][1]["name"], "mode")
        self.assertEqual(regs[0]["fields"][1]["msb"], 3)
        self.assertTrue(any("建议结构化" in w for w in warnings), warnings)

    def test_free_text_via_spec_md_also_reminded(self):
        """Markdown 寄存器表（自由文本）同样兼容并提醒。"""
        table = "| 寄存器 | 地址偏移 | 位域 | 属性 | 复位值 | 说明 |\n" \
                "|---|---|---|---|---|---|\n" \
                "| CTRL | 0x0 | en[0] | RW | 0 | 使能 |\n"
        regs, warnings = build_registers([{
            "name": "CTRL", "offset": "0x0", "fields": "en[0]",
            "access": "RW", "reset": "0"}], "demo")
        self.assertEqual(regs[0]["fields"][0]["name"], "en")
        self.assertTrue(any("建议结构化" in w for w in warnings))


class ValidatorNegativeTest(unittest.TestCase):
    """四类负例：任一失败必须拒绝生成，错误定位到「寄存器×字段」。"""

    def _refuse(self, table, *keywords):
        with self.assertRaises(RalError) as ctx:
            build_registers_and_validate(table)
        for keyword in keywords:
            self.assertIn(keyword, str(ctx.exception))

    def test_field_overlap_refused(self):
        self._refuse(
            [{"name": "ctrl", "offset": "0x0", "width": 32,
              "fields": [{"name": "a", "msb": 3, "lsb": 1, "access": "RW", "reset": 0},
                         {"name": "b", "msb": 2, "lsb": 0, "access": "RW", "reset": 0}]}],
            "重叠", "ctrl", "b", "a")

    def test_out_of_range_refused(self):
        # msb 超寄存器位宽
        self._refuse(
            [{"name": "ctrl", "offset": "0x0", "width": 16,
              "fields": [{"name": "a", "msb": 20, "lsb": 0, "access": "RW", "reset": 0}]}],
            "超出寄存器位宽", "ctrl", "a")
        # msb < lsb
        self._refuse(
            [{"name": "ctrl", "offset": "0x0",
              "fields": [{"name": "a", "msb": 1, "lsb": 4, "access": "RW", "reset": 0}]}],
            "msb(1) < lsb(4)", "ctrl", "a")
        # 复位值超字段位宽
        self._refuse(
            [{"name": "ctrl", "offset": "0x0",
              "fields": [{"name": "a", "msb": 3, "lsb": 0, "access": "RW", "reset": 0x1f}]}],
            "复位值", "超出字段位宽", "ctrl", "a")

    def test_address_conflict_and_alignment_refused(self):
        # 地址冲突
        self._refuse(
            [{"name": "r1", "offset": "0x0"},
             {"name": "r2", "offset": "0x0"}],
            "冲突", "r1", "r2")
        # 未按 4 字节对齐
        self._refuse(
            [{"name": "r1", "offset": "0x3"}],
            "对齐", "r1")

    def test_illegal_access_refused(self):
        # 字段级非法 access
        self._refuse(
            [{"name": "ctrl", "offset": "0x0",
              "fields": [{"name": "a", "msb": 1, "lsb": 0, "access": "XYZ", "reset": 0}]}],
            "access", "白名单", "ctrl", "a")
        # 寄存器级非法 access
        self._refuse(
            [{"name": "ctrl", "offset": "0x0", "access": "ZZZ"}],
            "access", "白名单", "ctrl")

    def test_generate_refuses_and_writes_nothing(self):
        """校验失败拒绝生成：一个字节都不落盘。"""
        parent, root = None, None
        import shutil
        import tempfile
        parent = tempfile.mkdtemp(prefix="w1-refuse-")
        try:
            root = os.path.join(parent, "demo")
            os.makedirs(root)
            base = make_sys(root, table=[{"name": "ctrl", "offset": "0x0",
                                          "fields": [{"name": "a", "msb": 3, "lsb": 1},
                                                     {"name": "b", "msb": 2, "lsb": 0}]}])
            with self.assertRaises(RalError):
                generate(base, "demo", "demo_dut", force=True)
            regmodel = os.path.join(base, "regmodel")
            self.assertFalse([fn for fn in os.listdir(regmodel) if not fn.startswith(".")],
                             "校验失败时不得写任何生成物")
        finally:
            if parent:
                shutil.rmtree(parent, ignore_errors=True)


def build_registers_and_validate(table):
    """build_registers + validate_registers 串联（generate 的校验链）。"""
    normalized, _warnings = build_registers(table, "demo")
    errors = validate_registers(normalized)
    if errors:
        raise RalError("寄存器表校验失败（拒绝生成）：\n  " + "\n  ".join(errors))
    return normalized


class CHeaderOutputTest(unittest.TestCase):
    def test_c_header_macros_follow_rggen_style(self):
        regs, _ = build_registers(GOOD_TABLE, "demo")
        text = build_c_header("demo", "demo_dut", regs, base_addr=0x1000)
        # 生成物标头与重生成命令
        self.assertIn("生成物，请勿手改", text)
        self.assertIn("python3 tools/gen_ral.py --sys-root <sys_root> --sys demo "
                      "--dut demo_dut --base-addr 0x1000 --force", text)
        # 基地址 / 寄存器偏移 / 位域 mask 宏（rggen-c-header 命名风格）
        self.assertIn("#define DEMO_BASE_ADDR 0x00001000", text)
        self.assertIn("#define DEMO_CTRL_BYTE_OFFSET 0x0", text)
        self.assertIn("#define DEMO_CTRL_MODE_BIT_WIDTH 3", text)
        self.assertIn("#define DEMO_CTRL_MODE_BIT_OFFSET 1", text)
        self.assertIn("#define DEMO_CTRL_MODE_BIT_MASK 0xe", text)
        self.assertIn("#define DEMO_STAT_DONE_BIT_MASK 0x1", text)
        # 结构体与 include guard
        self.assertIn("#ifndef DEMO_REGS_H", text)
        self.assertIn("uint32_t ctrl;", text)
        self.assertIn("} demo_regs_t;", text)

    def test_generate_emits_sv_and_c_header_and_diff_is_clean(self):
        parent, root = None, None
        import shutil
        import tempfile
        parent = tempfile.mkdtemp(prefix="w1-emit-")
        try:
            root = os.path.join(parent, "demo")
            os.makedirs(root)
            base = make_sys(root)
            generate(base, "demo", "demo_dut", force=True)
            for rel in ("regmodel/demo_ral_pkg.sv", "regmodel/demo_regs.h"):
                self.assertTrue(os.path.isfile(os.path.join(base, rel)), rel)
            sv = open(os.path.join(base, "regmodel/demo_ral_pkg.sv"), encoding="utf-8").read()
            self.assertIn("生成物，请勿手改", sv)
            self.assertIn("--base-addr 0x0", sv)
            # 重生成 diff 为空（同日重生成与归一化日期后完全一致）
            self.assertEqual(regen_diff(base, "demo"), [])
            # 篡改产物 → diff 报不一致
            with open(os.path.join(base, "regmodel/demo_regs.h"), "a", encoding="utf-8") as fh:
                fh.write("// drift\n")
            self.assertEqual(regen_diff(base, "demo"), ["regmodel/demo_regs.h"])
        finally:
            if parent:
                shutil.rmtree(parent, ignore_errors=True)


class GateIntegrationTest(RepoTest):
    def _scan(self, base, name="demo"):
        from framework.gates import ral
        return ral.scan(base, name, {}, {}, base)

    def test_gate_clean_after_generation(self):
        root = self.copy()
        base = make_sys(root)
        generate(base, "demo", "demo_dut", force=True)
        findings = self._scan(base)
        self.assertEqual(findings, [])

    def test_gate_flags_validator_failure_as_ral1(self):
        root = self.copy()
        base = make_sys(root, table=[{"name": "ctrl", "offset": "0x0",
                                      "fields": [{"name": "a", "msb": 3, "lsb": 1},
                                                 {"name": "b", "msb": 2, "lsb": 0}]}])
        findings = self._scan(base)
        ral1 = [f for f in findings if f["rule"] == "RAL1"]
        self.assertTrue(ral1)
        self.assertIn("校验器", ral1[0]["detail"])
        self.assertIn("重叠", ral1[0]["detail"])

    def test_gate_flags_regen_drift_as_ral6(self):
        root = self.copy()
        base = make_sys(root)
        generate(base, "demo", "demo_dut", force=True)
        self.assertEqual([f for f in self._scan(base) if f["rule"] == "RAL6"], [])
        # 改寄存器表不复位产物 → RAL6
        write_registers(root, "demo", [
            {"name": "ctrl", "offset": "0x8",
             "fields": [{"name": "en", "msb": 0, "lsb": 0, "access": "RW", "reset": 0}]}])
        findings = self._scan(base)
        ral6 = [f for f in findings if f["rule"] == "RAL6"]
        self.assertTrue(ral6, findings)
        self.assertIn("重生成", ral6[0]["detail"])
        # 篡改产物文件本身同样 RAL6
        write_registers(root, "demo", GOOD_TABLE)
        with open(os.path.join(base, "regmodel/demo_ral_pkg.sv"), "a", encoding="utf-8") as fh:
            fh.write("// hand edit\n")
        self.assertTrue([f for f in self._scan(base) if f["rule"] == "RAL6"])


if __name__ == "__main__":
    unittest.main()
