# 作者：vick
# 邮箱：ykun@yk9811.com

"""验收：辅助事件端口识别（tbgen.find_aux_pins）、tbgen 自动例化 uvm_tb_pins_if、
tbstruct 闸门 C1 新判据（已识别辅助端口均已例化连线）。

全部在临时目录构造，不写真实实例目录；交付包只用 tbgen 需要的最小形状
（input/<sys>_handoff.yaml + input/handoff/<pkg>/extracts/ports.json）。
"""

import json
import os
import shutil
import tempfile
import unittest

import yaml

from framework import tbgen
from framework.gates import tbstruct
from framework.tests.util import checkout_root, write


def _port(name, direction, width="1", desc="", clock="clk"):
    return {"name": name, "direction": direction, "width": width,
            "clock": clock, "description": desc}


def _base_ports():
    return [
        _port("clk", "input", "1", "时钟"),
        _port("rst_n", "input", "1", "复位，低有效"),
        _port("a_in", "input", "8", "操作数 a"),
        _port("y_out", "output", "9", "结果输出"),
    ]


def _make_instance(root, ports, sys_name="demo", dut="demo_dut"):
    """构造最小验证实例：返回实例根目录（= tbgen/tbstruct 的 sys_root/base）。"""
    sys_root = os.path.join(root, sys_name)
    pkg_id = "H-demo-20260101-01"
    pkg = os.path.join(sys_root, "input", "handoff", pkg_id)
    write(os.path.join(pkg, "extracts", "ports.json"), json.dumps(ports, ensure_ascii=False))
    write(os.path.join(sys_root, "input", "%s_handoff.yaml" % sys_name),
          yaml.safe_dump({"package": "handoff/%s" % pkg_id, "dut": dut},
                         allow_unicode=True, sort_keys=False))
    return sys_root


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


class AuxPinDetectTest(unittest.TestCase):
    """识别正反例：只认 DUT 输出方向、名字/说明命中关键字、非握手类。"""

    def test_recognizes_output_interrupt_vector(self):
        aux = tbgen.find_aux_pins(_base_ports() + [_port("intr_vec", "output", "8", "中断向量")])
        self.assertEqual([(p["name"], p["kind"], p["width"]) for p in aux],
                         [("intr_vec", "interrupt", 8)])

    def test_recognizes_alert_and_event_by_name(self):
        aux = tbgen.find_aux_pins(_base_ports() + [
            _port("foo_alert", "output", "2", ""),
            _port("evt_pulse", "output", "1", ""),
        ])
        self.assertEqual([(p["name"], p["kind"]) for p in aux],
                         [("foo_alert", "alert"), ("evt_pulse", "event")])

    def test_recognizes_by_description_only(self):
        # 名字不命中，但说明写明中断/事件/告警 → 识别（保守白名单内）。
        aux = tbgen.find_aux_pins(_base_ports() + [
            _port("flag_a", "output", "1", "指示中断"),
            _port("flag_b", "output", "1", "错误告警"),
            _port("flag_c", "output", "1", "完成事件脉冲"),
        ])
        self.assertEqual([(p["name"], p["kind"]) for p in aux],
                         [("flag_a", "interrupt"), ("flag_b", "alert"), ("flag_c", "event")])

    def test_does_not_recognize_input_or_inout(self):
        # 输入方向事件束留给手写（tbgen 不自动例化，避免与 clocking 驱动竞争）。
        aux = tbgen.find_aux_pins(_base_ports() + [
            _port("intr_in", "input", "4", "中断输入"),
            _port("alert_in", "inout", "1", "alert 双向"),
        ])
        self.assertEqual(aux, [])

    def test_does_not_recognize_handshake_and_plain_data(self):
        aux = tbgen.find_aux_pins(_base_ports() + [
            _port("evt_valid", "output", "1", "事件握手 valid"),   # 名字含握手类词
            _port("intr_ready", "output", "1", "中断握手 ready"),  # 名字含 ready
            _port("req_evt", "output", "1", ""),                   # req 握手
            _port("event_done", "output", "1", "握手信号"),        # 说明含「握手」
            _port("introduce_cnt", "output", "3", "词边界外不命中"),
            _port("evtimer", "output", "1", ""),                   # evtimer ≠ evt
        ])
        self.assertEqual(aux, [])

    def test_clk_rst_and_empty_table(self):
        self.assertEqual(tbgen.find_aux_pins([
            _port("clk", "output", "1", ""), _port("rst_n", "output", "1", "")]), [])
        self.assertEqual(tbgen.find_aux_pins([]), [])


class TbgenAuxPinsSkeletonTest(unittest.TestCase):
    """骨架产物断言：识别到的端口生成例化/下发，识别不到的什么都不生成。"""

    def _generate(self, ports):
        root = tempfile.mkdtemp(prefix="w5-tbgen-")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        sys_root = _make_instance(root, ports)
        tbgen.generate(sys_root, "demo", "demo_dut")
        base = os.path.join(sys_root, "testbench", "demo_dut")
        return {
            "sim_top": _read(os.path.join(base, "demo_dut_tb_sim_top.sv")),
            "tb_pkg": _read(os.path.join(base, "demo_dut_tb_pkg.sv")),
            "if": _read(os.path.join(base, "demo_dut_if.sv")),
            "tb_f": _read(os.path.join(base, "demo_dut_tb.f")),
            "stub": _read(os.path.join(base, "stub", "demo_dut_stub.sv")),
        }

    def test_generates_pins_if_wiring_and_config_db(self):
        files = self._generate(_base_ports() + [_port("intr_vec", "output", "8", "中断向量")])
        # sim_top：镜像连线 + 接口例化 + config_db 下发
        self.assertIn("wire [7:0] intr_vec_pins_ev;", files["sim_top"])
        self.assertIn("assign intr_vec_pins_ev = u_dut_if.intr_vec;", files["sim_top"])
        self.assertIn("uvm_tb_pins_if#(8) u_pins_intr_vec (.pins(intr_vec_pins_ev));",
                      files["sim_top"])
        self.assertIn('uvm_config_db#(intr_vec_pins_vif_t)::set(null, "*", "pins_intr_vec_vif", '
                      "u_pins_intr_vec);", files["sim_top"])
        # tb_pkg：vif 类型 typedef
        self.assertIn("typedef virtual uvm_tb_pins_if#(8) intr_vec_pins_vif_t;", files["tb_pkg"])
        # 生成物规矩：头部标记仍在
        self.assertIn(tbgen.GENERATED_MARK, files["sim_top"])
        # 编译清单：公共层 pins_if 已按顺序登记
        self.assertIn("../../../tb_uvm_common/hw/uvm_tb_pins_if.sv", files["tb_f"])
        # 辅助端口仍留在 <dut>_if（clocking 采样不变）
        self.assertIn("logic [7:0] intr_vec", files["if"])

    def test_no_aux_ports_generates_nothing(self):
        files = self._generate(_base_ports())
        self.assertNotIn("uvm_tb_pins_if", files["sim_top"])
        self.assertNotIn("pins_vif", files["sim_top"])
        self.assertNotIn("u_pins_", files["sim_top"])
        self.assertNotIn("uvm_tb_pins_if", files["tb_pkg"])
        # 公共层接口文件本身始终在编译清单里（W5 起固定登记），但平台侧无任何例化。
        self.assertIn("hw/uvm_tb_pins_if.sv", files["tb_f"])

    def test_non_recognized_ports_do_not_generate(self):
        # evt_valid/event_done/输入方向 intr 都不识别 → 不生成。
        files = self._generate(_base_ports() + [
            _port("evt_valid", "output", "1", "事件握手 valid"),
            _port("event_done", "output", "1", "握手信号"),
            _port("intr_in", "input", "4", "中断输入"),
        ])
        self.assertNotIn("u_pins_", files["sim_top"])
        self.assertNotIn("uvm_tb_pins_if", files["tb_pkg"])

    def test_common_pins_if_registered_in_common_layer(self):
        # 公共层新接口文件存在且被 README/编译约定登记（interface/endinterface 配对粗检）。
        path = os.path.join(checkout_root(), "tb_uvm_common", "hw", "uvm_tb_pins_if.sv")
        text = _read(path)
        self.assertIn("interface uvm_tb_pins_if #(", text)
        self.assertEqual(text.count("\ninterface "), text.count("\nendinterface"))
        for api in ("drive(", "sample()", "wait_change", "wait_level", "wait_pulse"):
            self.assertIn(api, text)


class TbstructC1GateTest(unittest.TestCase):
    """tbstruct C1 新判据：已识别辅助端口均已例化连线（临时目录，不写真实实例目录）。"""

    def _make_platform(self, sys_root, with_wiring=True, dut="demo_dut"):
        base = os.path.join(sys_root, "testbench", dut)
        write(os.path.join(base, "%s_if.sv" % dut),
              "interface %s_if (input logic clk, input logic rst_n);\n"
              "    logic [7:0] intr_vec;\nendinterface\n" % dut)
        write(os.path.join(base, "%s_tb_pkg.sv" % dut), "package %s_tb_pkg; endpackage\n" % dut)
        sim_top = "module %s_tb_sim_top;\n" % dut
        if with_wiring:
            sim_top += (
                "    wire [7:0] intr_vec_pins_ev;\n"
                "    assign intr_vec_pins_ev = u_dut_if.intr_vec;\n"
                "    uvm_tb_pins_if#(8) u_pins_intr_vec (.pins(intr_vec_pins_ev));\n"
                "    initial begin\n"
                '        uvm_config_db#(intr_vec_pins_vif_t)::set(null, "*", "pins_intr_vec_vif",'
                " u_pins_intr_vec);\n"
                "    end\n")
        sim_top += "    initial begin run_test(\"\"); end\nendmodule\n"
        write(os.path.join(base, "%s_tb_sim_top.sv" % dut), sim_top)
        write(os.path.join(base, "%s_tb.f" % dut), "# filelist\n")

    def _scan(self, ports, with_wiring=True):
        root = tempfile.mkdtemp(prefix="w5-gate-")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        sys_root = _make_instance(root, ports)
        self._make_platform(sys_root, with_wiring=with_wiring)
        return tbstruct.scan(sys_root, "demo", 4, {}, sys_root)

    def test_c1_passes_when_wired(self):
        findings = self._scan(_base_ports() + [_port("intr_vec", "output", "8", "中断向量")])
        self.assertEqual([f for f in findings if f["rule"] == "C1"], [])
        # 既有判据不被新代码破坏：最小平台无文件缺失（VG0 干净）。
        self.assertEqual([f for f in findings if f["rule"] == "VG0"], [])

    def test_c1_fails_when_not_wired(self):
        findings = self._scan(_base_ports() + [_port("intr_vec", "output", "8", "中断向量")],
                              with_wiring=False)
        c1 = [f for f in findings if f["rule"] == "C1"]
        self.assertEqual(len(c1), 1)
        self.assertIn("intr_vec", c1[0]["detail"])
        self.assertIn("pins_intr_vec_vif", c1[0]["detail"])

    def test_c1_silent_without_aux_ports(self):
        # 交付包没有识别到辅助端口：不生成也不判（新判据不误伤存量平台）。
        findings = self._scan(_base_ports(), with_wiring=False)
        self.assertEqual([f for f in findings if f["rule"] == "C1"], [])

    def test_c1_skips_platform_from_other_port_table(self):
        # 平台 <dut>_if 没有该端口名（换包/多实例）：跳过，避免虚假退回。
        root = tempfile.mkdtemp(prefix="w5-gate2-")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        sys_root = _make_instance(root, _base_ports() + [_port("intr_vec", "output", "8", "中断")])
        base = os.path.join(sys_root, "testbench", "demo_dut")
        write(os.path.join(base, "demo_dut_if.sv"),
              "interface demo_dut_if; endinterface\n")  # 不含 intr_vec
        write(os.path.join(base, "demo_dut_tb_pkg.sv"), "package demo_dut_tb_pkg; endpackage\n")
        write(os.path.join(base, "demo_dut_tb_sim_top.sv"), "module m; endmodule\n")
        write(os.path.join(base, "demo_dut_tb.f"), "# filelist\n")
        findings = tbstruct.scan(sys_root, "demo", 4, {}, sys_root)
        self.assertEqual([f for f in findings if f["rule"] == "C1"], [])


if __name__ == "__main__":
    unittest.main()
