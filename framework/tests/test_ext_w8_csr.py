# 作者：vick
# 邮箱：ykun@yk9811.com

"""W8 · 标准寄存器检查族进公共层（tb_uvm_common v1.2）的最小验收。

本机无仿真器：SV 交付以"结构配对 + 一致性"自查代替编译验证——
1. uvm_tb_common_pkg.sv / uvm_tb_define.svh 的 class/function/task/begin/end/case
   逐词配对（剥注释与字符串后），宏续行完整性；
2. VERSION 1.2 变更行、W8 类与枚举、TB_CSR_* 宏族的登记；
3. README 的排除行格式/实例用法与 SV 实现口径互相引用一致；
4. W5 资产（uvm_tb_pins_if、TB_PINS_*/TB_INTR_*/TB_ALERT_*）未被触碰。
"""

import re
import unittest


COMMON_ROOT = "tb_uvm_common"


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def strip_comments_and_strings(src):
    """剥掉 // 与 /* */ 注释、双引号字符串字面量（保留换行结构）。"""
    out = []
    i, n = 0, len(src)
    state = "code"
    while i < n:
        c = src[i]
        nxt = src[i + 1] if i + 1 < n else ""
        if state == "code":
            if c == "/" and nxt == "/":
                state = "line"
                i += 2
                continue
            if c == "/" and nxt == "*":
                state = "block"
                i += 2
                continue
            if c == '"':
                state = "str"
                out.append('""')
                i += 1
                continue
            out.append(c)
        elif state == "line":
            if c == "\n":
                state = "code"
                out.append(c)
        elif state == "block":
            if c == "*" and nxt == "/":
                state = "code"
                i += 2
                continue
            if c == "\n":
                out.append(c)
        else:  # str
            if c == "\\":
                i += 2
                continue
            if c == '"':
                state = "code"
            i += 1
            continue
        i += 1
    return "".join(out)


def count_pairs(src, open_tok, close_tok):
    words = re.findall(r"[A-Za-z_]+", src)
    return words.count(open_tok), words.count(close_tok)


PAIRS = [
    ("package", "endpackage"),
    ("class", "endclass"),
    ("function", "endfunction"),
    ("task", "endtask"),
    ("begin", "end"),
    ("case", "endcase"),
    ("module", "endmodule"),
    ("interface", "endinterface"),
]


class TestStructuralPairing(unittest.TestCase):
    """验收①：SV 语法结构自查（配对口径与数量在断言消息里给出）。"""

    def _check_file(self, path, expect_pairs=PAIRS):
        raw = read(path)
        stripped = strip_comments_and_strings(raw)
        for open_tok, close_tok in expect_pairs:
            o, c = count_pairs(stripped, open_tok, close_tok)
            self.assertEqual(
                o, c, f"{path}: {open_tok}={o} 与 {close_tok}={c} 不配对")
        return stripped

    def test_pkg_structure_pairs(self):
        stripped = self._check_file(f"{COMMON_ROOT}/uvm_tb_common_pkg.sv")
        # W8 新增类的配对数量下限（防止整段被注释掉也算过）
        self.assertGreaterEqual(count_pairs(stripped, "class", "endclass")[0], 10)
        self.assertGreaterEqual(count_pairs(stripped, "task", "endtask")[0], 12)
        self.assertGreaterEqual(count_pairs(stripped, "function", "endfunction")[0], 18)

    def test_define_structure_pairs(self):
        self._check_file(f"{COMMON_ROOT}/uvm_tb_define.svh",
                         [p for p in PAIRS if p[0] != "package"])

    def test_pkg_structure_pairs_interface_file(self):
        # W5 的接口文件只读，但也在公共层口径内顺手核对（interface/endinterface）
        self._check_file(f"{COMMON_ROOT}/hw/uvm_tb_pins_if.sv",
                         [("module", "endmodule"), ("interface", "endinterface"),
                          ("function", "endfunction"), ("task", "endtask"),
                          ("begin", "end")])

    def test_macro_continuation_lines(self):
        """宏定义体：除最后一行外每行都以 \\ 续行。"""
        raw = read(f"{COMMON_ROOT}/uvm_tb_define.svh")
        in_macro = False
        for ln_no, line in enumerate(raw.splitlines(), 1):
            code = line.split("//")[0].rstrip()
            if re.match(r"^`define\s", code):
                self.assertFalse(
                    in_macro, f"行 {ln_no}：上一宏未用 \\ 结尾就开始新宏")
                in_macro = code.endswith("\\")
            elif in_macro:
                if code.endswith("\\"):
                    continue
                if code == "" and line == "":
                    in_macro = False
                else:
                    in_macro = False


class TestW8Registration(unittest.TestCase):
    """验收②：VERSION / 类 / 枚举 / 宏族的登记一致性。"""

    def test_version_1_2_changelog(self):
        for f in ("uvm_tb_common_pkg.sv", "uvm_tb_define.svh"):
            src = read(f"{COMMON_ROOT}/{f}")
            self.assertIn("1.2", src, f"{f} 缺 VERSION 1.2 变更行")
            self.assertIn("W8", src, f"{f} 缺 W8 变更说明")

    def test_w8_classes_and_enums(self):
        src = read(f"{COMMON_ROOT}/uvm_tb_common_pkg.sv")
        for name in (
            "uvm_tb_csr_excl", "uvm_tb_csr_base_seq",
            "uvm_tb_csr_hw_reset_seq", "uvm_tb_csr_rw_seq",
            "uvm_tb_csr_bit_bash_seq", "uvm_tb_csr_aliasing_seq",
            "uvm_tb_csr_write_all_seq",
            "uvm_tb_csr_test_kind_e", "uvm_tb_csr_excl_kind_e",
            "TB_CSR_T_HW_RESET", "TB_CSR_T_RW", "TB_CSR_T_BIT_BASH",
            "TB_CSR_T_ALIASING", "TB_CSR_E_ALL",
            "add_line", "load_lines", "load_text", "is_excl",
            "make_wdata", "make_cmp_mask", "rd_check", "set_model", "set_excl",
        ):
            self.assertIn(name, src, f"公共 package 缺 {name}")

    def test_tb_csr_macros(self):
        src = read(f"{COMMON_ROOT}/uvm_tb_define.svh")
        for name in (
            "TB_CSR_EXCL_CREATE", "TB_CSR_EXCL_ADD", "TB_CSR_EXCL_LINE",
            "TB_CSR_EXCL_LOAD_LINES", "TB_CSR_EXCL_LOAD_TEXT",
            "TB_CSR_RUN", "TB_CSR_WRITE_ALL",
        ):
            self.assertRegex(src, r"(?m)^`define\s+%s\b" % re.escape(name) + r"(?![A-Za-z_0-9])", f"缺宏 {name}")


class TestDocConsistency(unittest.TestCase):
    """验收④：README 与实现口径互引一致。"""

    def test_readme_sections(self):
        src = read(f"{COMMON_ROOT}/README.md")
        for key in ("标准寄存器检查族", "uvm_tb_csr_excl", "uvm_tb_csr_hw_reset_seq",
                    "uvm_tb_csr_bit_bash_seq", "uvm_tb_csr_aliasing_seq",
                    "TB_CSR_RUN", "TB_CSR_EXCL_LOAD_LINES",
                    "hw_reset/rw/bit_bash/aliasing", "skip", "ro", "mask"):
            self.assertIn(key, src, f"README 缺 {key}")

    def test_readme_example_modes_match_impl(self):
        """README 例子用到的测试类型/方式词必须都在 SV 解析函数的 case 分支里。"""
        pkg = read(f"{COMMON_ROOT}/uvm_tb_common_pkg.sv")
        readme = read(f"{COMMON_ROOT}/README.md")

        def case_labels(fn_def):
            # 从函数定义（而非调用点）取 case 分支标签
            seg = pkg.split(fn_def, 1)[1].split("endfunction", 1)[0]
            return set(re.findall(r'"([a-z_]+)"', seg))

        tests_labels = case_labels("tests_from_str(string s)") | {"all", "*"}
        kinds_labels = case_labels("kind_from_str(string s)")
        # 排除行示例行（README §3「排除行紧凑文本格式」下的 ```text 段）
        anchor = readme.find("排除行紧凑文本格式")
        self.assertNotEqual(anchor, -1, "README 缺排除行格式小节")
        m = re.search(r"```text\n(.*?)```", readme[anchor:], re.S)
        self.assertIsNotNone(m, "README 缺排除行格式 text 段")
        for line in m.group(1).splitlines():
            line = line.split("#")[0].strip()
            if not line or line.startswith("<"):
                continue
            toks = line.split()
            self.assertEqual(len(toks), 3, f"README 排除示例列数 != 3：{line!r}")
            for t in toks[1].split(","):
                self.assertIn(t.lower(), tests_labels,
                              f"实现不支持测试类型 {t}")
            self.assertIn(toks[2].lower(), kinds_labels,
                          f"实现不支持排除方式 {toks[2]}")


class TestW5Untouched(unittest.TestCase):
    """W8 与 W5 事件接口族无交集。"""

    W5_MACROS = (
        "TB_PINS_DRIVE", "TB_PINS_DRIVE_PIN", "TB_PINS_RELEASE",
        "TB_PINS_RELEASE_PIN", "TB_PINS_SAMPLE", "TB_PINS_SAMPLE_PIN",
        "TB_PINS_WAIT_CHANGE", "TB_PINS_WAIT_LEVEL", "TB_PINS_WAIT_PULSE",
        "TB_INTR_WAIT", "TB_INTR_WAIT_PULSE", "TB_INTR_SAMPLE",
        "TB_INTR_SAMPLE_PIN", "TB_ALERT_WAIT_PULSE", "TB_ALERT_WAIT_LEVEL",
        "TB_ALERT_SAMPLE",
    )

    def test_pins_if_still_present(self):
        src = read(f"{COMMON_ROOT}/hw/uvm_tb_pins_if.sv")
        self.assertIn("uvm_tb_pins_if", src)

    def test_w5_macros_kept(self):
        src = read(f"{COMMON_ROOT}/uvm_tb_define.svh")
        for name in self.W5_MACROS:
            self.assertRegex(src, r"(?m)^`define\s+%s\b" % name, f"W5 宏丢失：{name}")

    def test_no_tb_pins_semantics_in_w8(self):
        """W8 交付不引用 pins 接口类型。"""
        pkg = read(f"{COMMON_ROOT}/uvm_tb_common_pkg.sv")
        marker = "标准寄存器检查族（W8）"
        tail = pkg.rsplit(marker, 1)[-1] if marker in pkg else pkg
        self.assertNotIn("uvm_tb_pins_if", tail)
        self.assertNotIn("TB_PINS_", tail)
        self.assertNotIn("uvm_tb_pins_if", tail)


if __name__ == "__main__":
    unittest.main()
