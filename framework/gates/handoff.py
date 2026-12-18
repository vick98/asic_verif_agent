# 作者：vick
# 邮箱：ykun@yk9811.com

"""交付包（handoff package）闸门：验证框架与开发框架的唯一接口。

HD1 清单合法；HD2 逐文件 sha256（item 缺 sha256 字段同样是违例）；
HD3 停点所需 kind 齐；HD4 provenance；HD5 包内无指向包外的绝对路径/软链/
中段 ..（realpath 口径）；HD6 包级别与停点匹配；HD7 包内 CHECKSUMS.sha256
存在时逐行校验（digest 与 MANIFEST 一致才写这份文件）。
"""

import hashlib
import os

import yaml

from framework.gates.common import finding

LEVEL_ORDER = {"plan": 0, "rtl": 1, "signoff": 2}

# 停点 → (最低包级别, 需要出现的 kind 前缀)。行 1 只要求 plan 级包，六类输入
# 语义组由 INPUT_GROUPS 另行核对（方案 §6.1）。
STOP_NEEDS = {
    1: ("plan", ()),
    12: ("rtl", ("rtl",)),
    15: ("signoff", ("netlist", "sdf")),
}

# 行 1（验证输入包验收）的六类输入语义组（方案 §6.1）：doc/code 替代组，
# 组内任一 kind 命中即齐备；寄存器/接口资料还可由 extracts 的结构化来源替代
# （registers.json/ports.json 非空即"代码替代文档"）；缺的类必须在 MANIFEST
# known_gaps 里按组名显式登记（"六类输入齐备**或明确缺失**"）。
INPUT_GROUPS = (
    ("算法文档", ("algorithm", "algo")),
    ("寄存器资料", ("register",)),
    ("接口资料", ("interface",)),
    ("子系统流程", ("flow",)),
    ("方案", ("plan",)),
    ("详设", ("spec",)),
)


def _input_group_findings(manifest, rel, pkg_dir=""):
    """HD3（行 1）：六类输入逐组核对，缺失且未登记 known_gaps 即违例。"""
    import json
    import os
    findings = []
    item_kinds = [str(item.get("kind") or "") for item in manifest.get("items") or []]
    declared = {str(item).strip() for item in manifest.get("known_gaps") or []}
    # doc/code 替代：结构化 extracts 可替代对应文档组。
    extract_ok = {}
    for name, group in (("registers.json", "寄存器资料"), ("ports.json", "接口资料")):
        path = os.path.join(pkg_dir, "extracts", name) if pkg_dir else ""
        try:
            with open(path, encoding="utf-8") as fh:
                extract_ok[group] = bool(json.load(fh))
        except (OSError, ValueError):
            extract_ok[group] = False
    for group, kinds in INPUT_GROUPS:
        if any(k == kind or kind.startswith(k + "_")
               for kind in item_kinds for k in kinds):
            continue
        if group in declared or extract_ok.get(group):
            continue
        findings.append(finding("HD3", rel,
                                "输入包缺 %s（替代组 kind：%s；寄存器/接口可由 extracts "
                                "结构化来源替代）；确属缺失时在 MANIFEST "
                                "known_gaps 按组名登记" % (group, "/".join(kinds))))
    return findings


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _inside(root, path):
    """path（按 realpath 解析软链与 .. 后）是否落在 root 目录内。"""
    root_real = os.path.realpath(root)
    path_real = os.path.realpath(path)
    return path_real == root_real or path_real.startswith(root_real + os.sep)


def _check_checksums(pkg_dir):
    """HD7：包内 CHECKSUMS.sha256 存在时逐行校验（格式 "digest␣␣path"）。

    行与包内文件对不上（digest 不一致或文件缺失）都记违例；清单项的 sha256
    校验在 HD2，两处独立成证据。
    """
    rel = os.path.join(os.path.basename(pkg_dir), "CHECKSUMS.sha256").replace(os.sep, "/")
    path = os.path.join(pkg_dir, "CHECKSUMS.sha256")
    findings = []
    if not os.path.isfile(path):
        return findings
    with open(path, encoding="utf-8", errors="replace") as fh:
        for lineno, line in enumerate(fh, 1):
            text = line.strip()
            if not text or text.startswith("#"):
                continue
            digest, _, rel_path = text.partition("  ")
            digest = digest.strip()
            if not rel_path:
                # 只有一个空格或用制表符分隔的行按坏行处理，不猜格式。
                findings.append(finding("HD7", rel, "第 %d 行格式应为“digest␣␣path”：%s"
                                        % (lineno, text[:60])))
                continue
            rel_path = rel_path.strip()
            target = os.path.join(pkg_dir, rel_path)
            if not os.path.isfile(target):
                findings.append(finding("HD7", rel, "CHECKSUMS 列出的文件不存在：%s" % rel_path))
                continue
            actual = _sha256(target)
            if actual != digest.lower():
                findings.append(finding("HD7", rel, "CHECKSUMS 不一致：%s（记录 %s… / 实际 %s…）"
                                        % (rel_path, digest[:12], actual[:12])))
    return findings


def load_handoff(base):
    """读 input/<sys>_handoff.yaml；返回 (manifest, package_dir, findings)。"""
    name = os.path.basename(os.path.abspath(base).rstrip(os.sep))
    rel = "input/%s_handoff.yaml" % name
    path = os.path.join(base, rel)
    if not os.path.isfile(path):
        return {}, "", [finding("HD0", rel, "缺交付包导入声明 input/%s_handoff.yaml" % name)]
    try:
        with open(path, encoding="utf-8") as fh:
            spec = yaml.safe_load(fh) or {}
    except (yaml.YAMLError, UnicodeDecodeError, OSError) as exc:
        return {}, "", [finding("HD1", rel, "导入声明解析失败：%s" % exc)]
    pkg_rel = str(spec.get("package") or "").strip()
    if not pkg_rel:
        return {}, "", [finding("HD1", rel, "导入声明缺 package")]
    pkg_dir = os.path.join(base, "input", pkg_rel)
    # HD5：package 字段也要包内（input/ 下）——拦 input/handoff/../… 这类中段外逃。
    if os.path.isabs(pkg_rel) or not _inside(os.path.join(base, "input"), pkg_dir):
        return {}, "", [finding("HD5", rel, "package 必须指向 input/ 包内目录：%s" % pkg_rel)]
    manifest_path = os.path.join(pkg_dir, "MANIFEST.yaml")
    if not os.path.isfile(manifest_path):
        return {}, pkg_dir, [finding("HD1", pkg_rel, "交付包缺 MANIFEST.yaml")]
    try:
        with open(manifest_path, encoding="utf-8") as fh:
            manifest = yaml.safe_load(fh) or {}
    except (yaml.YAMLError, UnicodeDecodeError, OSError) as exc:
        return {}, pkg_dir, [finding("HD1", pkg_rel, "MANIFEST.yaml 解析失败：%s" % exc)]
    return manifest, pkg_dir, []


def scan(root, name, stop, state, base):
    manifest, pkg_dir, findings = load_handoff(base)
    if findings:
        return findings
    sid = int(stop["id"])
    rel = "input/%s_handoff.yaml" % name
    # HD1
    if manifest.get("schema_version") != 1:
        findings.append(finding("HD1", rel, "schema_version 应为 1"))
    for key in ("package_id", "level", "source", "items"):
        if not manifest.get(key):
            findings.append(finding("HD1", rel, "MANIFEST 缺 %s" % key))
    level = str(manifest.get("level") or "")
    if level not in LEVEL_ORDER:
        findings.append(finding("HD1", rel, "level 取值非法：%s" % level))
    # HD2：逐文件 sha256；item 缺 sha256 字段不再跳过——没有基准就无从核对完整性。
    items = manifest.get("items") or []
    covered = set()
    for item in items:
        item_rel = str(item.get("path") or "")
        if not item_rel:
            findings.append(finding("HD2", rel, "MANIFEST items 缺 path"))
            continue
        path = os.path.join(pkg_dir, item_rel)
        covered.add(os.path.normpath(path))
        if not os.path.isfile(path):
            findings.append(finding("HD2", pkg_rel_item(pkg_dir, item_rel), "交付包缺少文件 %s" % item_rel))
            continue
        expected = str(item.get("sha256") or "")
        actual = _sha256(path)
        if not expected:
            findings.append(finding("HD2", item_rel, "MANIFEST item 缺 sha256 字段：%s" % item_rel))
        elif expected != actual:
            findings.append(finding("HD2", item_rel, "sha256 不一致（MANIFEST %s… / 实际 %s…）"
                                    % (expected[:12], actual[:12])))
    # 包内多出的普通文件（MANIFEST/CHECKSUMS/README 除外）
    for dirpath, dirnames, files in os.walk(pkg_dir):
        dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
        for fn in sorted(files):
            path = os.path.normpath(os.path.join(dirpath, fn))
            if path in covered:
                continue
            if fn in ("MANIFEST.yaml", "CHECKSUMS.sha256", "README.md", "CONVENTIONS.md"):
                continue
            findings.append(finding("HD2", os.path.relpath(path, base).replace(os.sep, "/"),
                                    "包内文件未在 MANIFEST items 登记"))
    # HD3/HD6：行 1 按六类输入语义组核对（方案 §6.1），行 12/15 按包级别与 kind。
    need = STOP_NEEDS.get(sid)
    if need:
        min_level, kinds = need
        if LEVEL_ORDER.get(level, -1) < LEVEL_ORDER[min_level]:
            findings.append(finding("HD6", rel, "停点 %d 需要 %s 级交付包，当前 %s" % (sid, min_level, level)))
        item_kinds = [str(item.get("kind") or "") for item in items]
        for kind in kinds:
            if not any(k == kind or k.startswith(kind + "_") for k in item_kinds):
                findings.append(finding("HD3", rel, "交付包缺 kind=%s" % kind))
    if sid == 1:
        findings.extend(_input_group_findings(manifest, rel, pkg_dir))
    # HD4
    source = manifest.get("source") or {}
    for key in ("framework", "sys", "rule_version"):
        if not source.get(key):
            findings.append(finding("HD4", rel, "MANIFEST source 缺 %s" % key))
    # HD5：绝对路径 / 起始 .. / 中段 ..（realpath 越出包目录）都拒绝。
    for item in items:
        item_rel = str(item.get("path") or "")
        if os.path.isabs(item_rel) or item_rel.startswith(".."):
            findings.append(finding("HD5", rel, "包内路径必须是包内相对路径：%s" % item_rel))
        elif not _inside(pkg_dir, os.path.join(pkg_dir, item_rel)):
            findings.append(finding("HD5", rel, "item 路径越出包目录（含中段 ..）：%s" % item_rel))
    for dirpath, dirnames, files in os.walk(pkg_dir):
        for fn in files:
            path = os.path.join(dirpath, fn)
            if os.path.islink(path):
                findings.append(finding("HD5", os.path.relpath(path, base).replace(os.sep, "/"),
                                        "交付包内不允许软链"))
    # HD7：包内带 CHECKSUMS.sha256 时逐行校验。
    findings.extend(_check_checksums(pkg_dir))
    return findings


def pkg_rel_item(pkg_dir, item_rel):
    """包内文件缺失时的展示路径。"""
    return os.path.join(os.path.basename(pkg_dir), item_rel).replace(os.sep, "/")
