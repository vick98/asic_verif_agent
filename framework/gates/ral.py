# 作者：vick
# 邮箱：ykun@yk9811.com

"""寄存器模型闸门（RAL1–RAL6）。

W1 增强：RAL1 增加「生成器校验器通过」前置判据（registers.json 非空时，
用 tools/gen_ral 的解析+校验链跑一遍，任一失败记 RAL1）；新增 RAL6
「重生成 diff 为空」轻量检查（用 gen_ral 重生成与现存产物比对，不一致报错，
等效 OpenTitan 构建时自动再生成）。
"""

import json
import os
import re

from framework.gates.common import files_under, finding, read_rel
from framework.gates.handoff import load_handoff


def _registers(pkg_dir):
    if not pkg_dir:
        return []
    path = os.path.join(pkg_dir, "extracts", "registers.json")
    if not os.path.isfile(path):
        return []
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    return data if isinstance(data, list) else data.get("registers") or []


def _validator_findings(name, regs):
    """RAL1 前置判据：生成器即校验器，解析或校验任一失败即违例。"""
    try:
        from tools.gen_ral import RalError, build_registers, validate_registers
    except ImportError as exc:
        return [finding("RAL1", "extracts/registers.json", "无法加载 gen_ral 校验器：%s" % exc)]
    try:
        normalized, _warnings = build_registers(regs, name)
    except RalError as exc:
        return [finding("RAL1", "extracts/registers.json", "寄存器表解析失败：%s" % exc)]
    errors = validate_registers(normalized)
    if errors:
        return [finding("RAL1", "extracts/registers.json",
                        "生成前校验器未通过（拒绝生成）：\n  " + "\n  ".join(errors))]
    return []


def scan(root, name, stop, state, base):
    rel = "env_doc/%s_ral_spec.md" % name
    text = read_rel(base, rel)
    findings = []
    if not text:
        return [finding("RAL0", rel, "缺少寄存器模型规格 %s" % rel)]
    _manifest, pkg_dir, _ = load_handoff(base)
    regs = _registers(pkg_dir)
    if not regs and ("无寄存器" in text or "无需 RAL" in text or "no registers" in text.lower()):
        return findings
    # RAL1 前置判据：生成器校验器通过（位域/地址/access/复位值任一失败即拒）
    if regs:
        findings.extend(_validator_findings(name, regs))
    ral_files = files_under(base, "regmodel")
    if not ral_files:
        findings.append(finding("RAL1", "regmodel/", "没有 regmodel/ 生成物"))
        return findings
    code = "\n".join(read_rel(base, fn) for fn in ral_files if fn.endswith((".sv", ".svh", ".v")))
    for reg in regs:
        reg_name = str(reg.get("name") or "")
        if reg_name and reg_name not in code and reg_name not in text:
            findings.append(finding("RAL1", rel, "规格寄存器 %s 未出现在 RAL 规格/代码" % reg_name))
    if "hdl_path_root" not in code and "hdl_path" not in code:
        findings.append(finding("RAL2", "regmodel/", "寄存器实例缺 hdl_path_root（后门路径）"))
    if "adapter" not in code.lower() or "predictor" not in code.lower():
        findings.append(finding("RAL5", "regmodel/", "RAL 缺 adapter/predictor 连接"))
    if "未映射" not in text and "unmapped" not in text.lower():
        findings.append(finding("RAL3", rel, "未说明未映射地址访问的报错检查"))
    for fn in ral_files:
        if fn.endswith((".sv", ".svh", ".v", ".h")):
            body = read_rel(base, fn)
            if "生成物" not in body:
                findings.append(finding("RAL4", fn, "生成物未标“生成物，请勿手改”"))
                break
    # RAL6：重生成 diff 为空（regmodel 产物与当前寄存器表必须一致）
    try:
        from tools.gen_ral import RalError, regen_diff
        diffs = regen_diff(base, name)
    except RalError as exc:
        findings.append(finding("RAL6", "regmodel/%s_ral_pkg.sv" % name,
                                "重生成检查失败：%s" % exc))
    except (OSError, ValueError) as exc:
        findings.append(finding("RAL6", "regmodel/%s_ral_pkg.sv" % name,
                                "重生成检查失败：%s" % exc))
    else:
        for diff_rel in diffs:
            findings.append(finding(
                "RAL6", diff_rel,
                "重生成与现存产物不一致（执行产物头部的重生成命令加 --force 重生成后提交）"))
    return findings
