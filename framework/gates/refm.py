# 作者：vick
# 邮箱：ykun@yk9811.com

"""参考模型/检查器闸门（VG1–VG7 + golden 登记）。"""

import json
import os
import re

from framework.gates.common import (
    cited_decisions, files_under, finding, read, read_rel,
)
from framework.tbgen import SKELETON_MARKS

REFM_MODES = ("sv", "sv_partial", "c_model", "none")


def _platforms(base):
    tb = os.path.join(base, "testbench")
    if not os.path.isdir(tb):
        return []
    return [name for name in sorted(os.listdir(tb))
            if os.path.isdir(os.path.join(tb, name))
            and any(fn.endswith("_tb_pkg.sv") for fn in os.listdir(os.path.join(tb, name)))]


def _vplan_ids(base, name):
    text = read_rel(base, "vplan_doc/%s_vplan.md" % name)
    return set(re.findall(r"VP-[A-Za-z0-9_]+-\d{3}", text))


def scan(root, name, stop, state, base):
    findings = []
    platforms = _platforms(base)
    if not platforms:
        return [finding("VG1", "testbench/", "没有 UVM 平台，无法核对检查器")]
    dut = platforms[0]
    refm = read_rel(base, "env_doc/%s_refm_spec.md" % dut)
    scb = read_rel(base, "env_doc/%s_scb_spec.md" % dut)
    assert_spec = read_rel(base, "env_doc/%s_assert_spec.md" % name)
    contract = read_rel(base, "env_doc/%s_refm_contract.md" % name)
    for path, text in (("env_doc/%s_refm_spec.md" % dut, refm),
                       ("env_doc/%s_scb_spec.md" % dut, scb),
                       ("env_doc/%s_assert_spec.md" % name, assert_spec),
                       ("env_doc/%s_refm_contract.md" % name, contract)):
        if not text:
            findings.append(finding("VG0", path, "缺少规格文档 %s" % path))
    # VG1：功能点 → checker 归属（在 env_doc/ 任一文档出现即可）
    env_text = refm + scb + assert_spec + contract
    for pid in sorted(_vplan_ids(base, name)):
        if pid not in env_text:
            findings.append(finding("VG1", "env_doc/", "功能点 %s 没有 checker/oracle 归属" % pid))
    # VG2：refm_mode
    mode = ""
    match = re.search(r"refm[_ ]?mode\s*[:：]\s*([A-Za-z_]+)", contract, re.I)
    if match:
        mode = match.group(1).lower()
    if not mode:
        findings.append(finding("VG2", "env_doc/%s_refm_contract.md" % name,
                                "未登记 refm_mode（sv/sv_partial/c_model/none）"))
    elif mode not in REFM_MODES:
        findings.append(finding("VG2", "env_doc/%s_refm_contract.md" % name,
                                "refm_mode 非法：%s" % mode))
    if mode == "none":
        # 引用 = 契约正文里出现完整且有效（存在、未撤回）的裁决号。
        # 契约里含 "DUT" 这类含字母 D 的词不构成引用。
        if not cited_decisions(contract, state):
            findings.append(finding("VG2", "env_doc/%s_refm_contract.md" % name,
                                    "refm_mode=none 但未引用已入库裁决号"
                                    "（存在且未撤回的 D<阶段>-NNN）"))
    # VG3：C 模型接入契约（方案 §8.3）：本框架只接入既有 C/SV 模型，不编写、
    # 不校准——manifest 必须给出 API/入口、版本与摘要（缺任一阻断）；校准材料
    # 属外部交付信息，可登记不要求，本框架不再生产校准记录。
    manifest_path = os.path.join(base, "model_manifest.json")
    if mode == "c_model":
        if not os.path.isfile(manifest_path):
            findings.append(finding("VG3", "model_manifest.json", "c_model 模式缺 model_manifest.json"))
        else:
            try:
                with open(manifest_path, encoding="utf-8") as fh:
                    manifest = json.load(fh)
            except (OSError, ValueError) as exc:
                manifest = {}
                findings.append(finding("VG3", "model_manifest.json", "manifest 解析失败：%s" % exc))
            if not manifest.get("digest"):
                findings.append(finding("VG3", "model_manifest.json", "缺 digest"))
            if not str(manifest.get("version") or "").strip():
                findings.append(finding("VG3", "model_manifest.json", "缺 version（模型版本与来源）"))
            if not (str(manifest.get("api") or "").strip()
                    or str(manifest.get("entry") or "").strip()):
                findings.append(finding("VG3", "model_manifest.json",
                                        "缺 api/entry（接入 API 或入口函数签名）"))
    # VG4：scoreboard 三条件
    for word in ("输出", "断言", "超时"):
        if word not in scb:
            findings.append(finding("VG4", "env_doc/%s_scb_spec.md" % dut,
                                    "scoreboard 规格缺“%s”条件" % word))
    # VG5：断言 disable iff + cover
    if assert_spec:
        if "disable iff" not in assert_spec and "disable_iff" not in assert_spec:
            findings.append(finding("VG5", "env_doc/%s_assert_spec.md" % name,
                                    "断言规格缺 disable iff 复位处理"))
        if "cover" not in assert_spec:
            findings.append(finding("VG5", "env_doc/%s_assert_spec.md" % name,
                                    "断言规格缺 companion cover"))
    # VG8：CHECK-ID 实现落点（方案 §6.3）：VSPEC 比对节点表里的每个 CHECK-ID
    # 必须在 env_doc 规格（scb/assert/refm/contract）或平台代码里接住——
    # V3 只做规格闭合，悬空 CHECK 在 V8 阻断。
    comp_files = [fn for fn in files_under(base, "testbench/%s" % dut)
                  if "/comp/" in fn and fn.endswith((".sv", ".svh", ".v"))]
    vspec_rel = "vplan_doc/%s_vspec.md" % name
    vspec_text = read_rel(base, vspec_rel)
    if vspec_text:
        check_ids = sorted(set(re.findall(r"CHECK-[A-Za-z0-9_]+-\d{3}", vspec_text)))
        spec_text = refm + scb + assert_spec + contract
        for cid in check_ids:
            landed = cid in spec_text
            if not landed:
                for rel_code in comp_files:
                    if cid in read(os.path.join(base, rel_code)):
                        landed = True
                        break
            if not landed:
                findings.append(finding("VG8", "env_doc/",
                                        "VSPEC 比对节点 %s 没有 spec/代码落点（scb/断言/refm/comp 接住）" % cid))
    # VG6/独立性与透传：代码层
    if not comp_files:
        findings.append(finding("VG1", "testbench/%s/comp/" % dut, "没有组件实现 comp/"))
    for rel in comp_files:
        code = read(os.path.join(base, rel))
        # 骨架残留：透传实现、生成器骨架标记（"骨架未填写"/REFM_PENDING）都算未实现。
        if "return in;" in code or any(mark in code for mark in SKELETON_MARKS):
            findings.append(finding("VG7", rel, "参考模型仍为透传/骨架"))
        if "GOLDEN_TOL" in code and "fx tol" not in code and "fx-tol" not in code:
            findings.append(finding("VG6", rel, "容差未注明来自 fx tol 输出", level="hint"))
    # golden 登记
    findings.extend(_golden(base, state))
    return findings


def _golden(base, state):
    findings = []
    registered = {row.get("data"): row for row in (state.get("golden") or [])}
    data_dir = os.path.join(base, "testbench")
    for dirpath, dirnames, files in os.walk(data_dir):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        if os.path.basename(dirpath) != "data":
            continue
        for fn in sorted(files):
            rel = os.path.relpath(os.path.join(dirpath, fn), base).replace(os.sep, "/")
            if rel not in registered:
                findings.append(finding("golden", rel, "参考数据未登记：golden register --data %s ..." % rel))
    return findings


def scan_golden(root, name, stop, state, base):
    """golden 闸门：参考数据必须已登记且新鲜。"""
    return _golden(base, state)
