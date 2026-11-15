# 作者：vick
# 邮箱：ykun@yk9811.com

"""平台骨架闸门（VG0/VGF、C0/C1）：文件清单、生成物标记、例化与连接。

骨架标记残留不在这里查：本闸门只登记在停点 4（骨架停点，允许骨架标记），
后续停点由 refm（comp/ 的 REFM_PENDING/骨架未填写）与 tc（T6，用例文件）
分别清零——原先"stop≥10 总量兜底"的分支按模型取值永远走不到，已删。

C1（W5 新判据）：交付包里按 framework/tbgen.find_aux_pins 保守规则识别出的辅助
事件端口（中断/alert/事件脉冲类），必须在 sim_top 里例化公共 uvm_tb_pins_if
（`u_pins_<端口>`）并 config_db 下发（key `pins_<端口>_vif`）。交付包缺失或
解析失败时该判据退化为不检查（包完整性由 handoff 闸门负责）。
"""

import os
import re

from framework.gates.common import files_under, finding, read
from framework.tbgen import find_aux_pins, handoff_package, load_ports

GENERATED_MARK = "生成物，请勿手改"


def _recognized_aux_pins(base, name):
    """交付包中被 tbgen 保守规则识别的辅助事件端口；包缺失/异常时返回 []。"""
    try:
        return find_aux_pins(load_ports(handoff_package(base, name)))
    except Exception:
        # 交付包缺失/ports.json 损坏不在本判据管（handoff 闸门负责），这里静默退化。
        return []


def _platforms(base):
    tb = os.path.join(base, "testbench")
    if not os.path.isdir(tb):
        return []
    out = []
    for name in sorted(os.listdir(tb)):
        path = os.path.join(tb, name)
        if os.path.isdir(path) and any(fn.endswith("_tb_pkg.sv") for fn in os.listdir(path)):
            out.append(name)
    return out


def scan(root, name, stop, state, base):
    findings = []
    platforms = _platforms(base)
    if not platforms:
        return [finding("VG0", "testbench/", "没有 testbench/<dut>/ 平台（缺 *_tb_pkg.sv）")]
    aux_pins = _recognized_aux_pins(base, name)
    for dut in platforms:
        prefix = "testbench/%s/" % dut
        files = files_under(base, prefix.rstrip("/"))
        needed = {
            "_if.sv": "接口",
            "_tb_pkg.sv": "平台包",
            "_sim_top.sv": "仿真顶层",
            "_tb.f": "编译清单",
        }
        got = " ".join(files)
        for suffix, what in needed.items():
            if not any(fn.endswith(suffix) for fn in files):
                findings.append(finding("VG0", prefix, "%s缺 %s 文件（%s）" % (dut, what, suffix)))
        # C0：sim_top 例化 DUT / 接口；不做编译期检查，静态核对名字
        sim_top = next((rel for rel in files if rel.endswith("_sim_top.sv")), "")
        if sim_top:
            text = read(os.path.join(base, sim_top))
            if "run_test" not in text:
                findings.append(finding("C0", sim_top, "sim_top 未见 run_test()"))
            if "interface" not in text and ".*" not in text:
                findings.append(finding("C0", sim_top, "sim_top 未见接口例化/连接", level="hint"))
            # C1：已识别辅助事件端口均已例化连线并 config_db 下发（存在性检查，W5）。
            # 平台不是由该端口表生成（<dut>_if 里根本没有该端口名）时跳过，避免误伤
            # 多实例/换包的存量平台。
            if aux_pins:
                if_path = os.path.join(base, prefix, "%s_if.sv" % dut)
                if_text = read(if_path) if os.path.isfile(if_path) else ""
                for pin in aux_pins:
                    pname = pin["name"]
                    if not re.search(r"(?<![0-9A-Za-z_])%s(?![0-9A-Za-z_])" % re.escape(pname),
                                     if_text):
                        continue
                    if "u_pins_%s" % pname not in text or "pins_%s_vif" % pname not in text:
                        findings.append(finding(
                            "C1", sim_top,
                            "%s 已识别辅助事件端口 %s（%s）未例化连线/未 config_db 下发："
                            "sim_top 应有 u_pins_%s（uvm_tb_pins_if）与 key pins_%s_vif；"
                            "确认不需要时按审查豁免走，不要静默删端口"
                            % (dut, pname, pin["kind"], pname, pname)))
        # VGF：生成物登记
        for rel in files:
            if not rel.endswith((".sv", ".svh", ".v")):
                continue
            text = read(os.path.join(base, rel))
            if "生成物" in text and GENERATED_MARK not in text:
                findings.append(finding("VGF", rel, "生成物头部缺少“生成物，请勿手改”标记"))
    return findings
