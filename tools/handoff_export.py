#!/usr/bin/env python3
# 作者：vick
# 邮箱：ykun@yk9811.com

"""从开发框架子系统导出验证交付包（handoff package）。

独立、只读：只读 dev-root 下的文档/RTL/网表，不 import 开发框架代码。
产出 handoff/<pkg-id>/：MANIFEST.yaml + README.md + CONVENTIONS.md +
CHECKSUMS.sha256 + docs/ + extracts/ +（按级别）rtl/ netlist/ golden/ model/。

用法：
  python3 tools/handoff_export.py --dev-root /path/to/timing_sys --level plan
  python3 tools/handoff_export.py --dev-root ... --level rtl --out handoff
  python3 tools/handoff_export.py --dev-root ... --level signoff --netlist x.v --sdf x.sdf
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import sys

import yaml

LEVELS = ("plan", "rtl", "signoff")
DOC_DIRS = ("info_input", "flow_doc", "plan_doc", "spec_doc")
# 六类输入语义组的显式输入（方案 §6.1）：文件或目录，导出为独立 kind，
# 使"算法/寄存器/接口"三组不必依赖 known_gaps 登记。
EXPLICIT_INPUTS = (
    ("--algorithm", "algorithm", "docs/algo_doc"),
    ("--register", "register", "docs/register_doc"),
    ("--interface", "interface", "docs/interface_doc"),
)
TABLE_SEP = re.compile(r"^\|[\s\-:|]+\|$")


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_text(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def tables(text):
    """返回 [(headers, rows)]；只解析 markdown 表。"""
    out, block = [], []
    for line in text.split("\n"):
        s = line.strip()
        if s.startswith("|"):
            if TABLE_SEP.match(s):
                continue
            block.append([c.strip().strip("`") for c in s.strip("|").split("|")])
        else:
            if block:
                out.append((block[0], block[1:]))
                block = []
    if block:
        out.append((block[0], block[1:]))
    return out


def section(text, keyword):
    parts = re.split(r"(?m)^##\s+", text)
    for part in parts[1:]:
        lines = part.split("\n")
        title = re.sub(r"^§?\s*\d+\s*[.、]?\s*", "", lines[0].strip())
        if keyword in title:
            return "\n".join(lines[1:])
    return ""


def column(headers, *names):
    for i, head in enumerate(headers):
        if any(name in head for name in names):
            return i
    return -1


def cell(row, index):
    return row[index].strip() if 0 <= index < len(row) else ""


def parse_ports(text):
    body = section(text, "端口") or text
    for headers, rows in tables(body):
        if column(headers, "名字") >= 0 and column(headers, "方向") >= 0:
            idx = [column(headers, "名字"), column(headers, "方向"), column(headers, "位宽"),
                   column(headers, "时钟域"), column(headers, "说明")]
            return [{"name": cell(row, idx[0]), "direction": cell(row, idx[1]),
                     "width": cell(row, idx[2]), "clock": cell(row, idx[3]),
                     "description": cell(row, idx[4])}
                    for row in rows if cell(row, idx[0])]
    return []


def parse_registers(text):
    body = section(text, "寄存器") or text
    for headers, rows in tables(body):
        if column(headers, "寄存器") >= 0 or column(headers, "地址偏移") >= 0:
            idx = [column(headers, "寄存器", "名字"), column(headers, "地址偏移"),
                   column(headers, "位域"), column(headers, "属性"),
                   column(headers, "复位值"), column(headers, "说明")]
            return [{"name": cell(row, idx[0]), "offset": cell(row, idx[1]),
                     "fields": cell(row, idx[2]), "access": cell(row, idx[3]),
                     "reset": cell(row, idx[4]), "description": cell(row, idx[5])}
                    for row in rows if cell(row, idx[0])]
    return []


def parse_testpoints(text):
    body = section(text, "测试要点") or ""
    for headers, rows in tables(body):
        idx = [column(headers, "编号"), column(headers, "场景"), column(headers, "激励"),
               column(headers, "期望"), column(headers, "来源")]
        if idx[0] >= 0:
            return [{"id": cell(row, idx[0]), "scene": cell(row, idx[1]),
                     "stimulus": cell(row, idx[2]), "expect": cell(row, idx[3]),
                     "source": cell(row, idx[4])}
                    for row in rows if cell(row, idx[0])]
    return []


def parse_trace_anchors(text):
    """输入要点表：编号/文件/要点/可信度/备注。"""
    body = section(text, "输入文档") or text
    for headers, rows in tables(body):
        idx = [column(headers, "编号"), column(headers, "文件"), column(headers, "要点"),
               column(headers, "可信度")]
        if idx[0] >= 0 and idx[2] >= 0:
            return [{"id": cell(row, idx[0]), "file": cell(row, idx[1]),
                     "point": cell(row, idx[2]), "credibility": cell(row, idx[3])}
                    for row in rows if cell(row, idx[0])]
    return []


def add_item(items, pkg_dir, rel, kind, source_rel):
    path = os.path.join(pkg_dir, rel)
    if not os.path.isfile(path):
        return
    items.append({"kind": kind, "path": rel.replace(os.sep, "/"),
                  "sha256": sha256(path), "size": os.path.getsize(path),
                  "source_rel": source_rel})


def copy_docs(dev_root, pkg_dir, items):
    sys_name = os.path.basename(os.path.abspath(dev_root.rstrip(os.sep)))
    all_text = {}
    for folder in DOC_DIRS:
        src_dir = os.path.join(dev_root, folder)
        if not os.path.isdir(src_dir):
            continue
        for name in sorted(os.listdir(src_dir)):
            if not name.endswith(".md"):
                continue
            src = os.path.join(src_dir, name)
            rel = os.path.join("docs", folder, name)
            dst = os.path.join(pkg_dir, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            add_item(items, pkg_dir, rel, folder.replace("_input", "").replace("_doc", ""),
                     os.path.join(folder, name))
            all_text[rel] = read_text(src)
    return all_text


def find_netlist(dev_root, explicit=""):
    if explicit:
        return explicit if os.path.isabs(explicit) else os.path.join(dev_root, explicit)
    for folder in ("dc", "synth_runs"):
        base = os.path.join(dev_root, folder)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, files in os.walk(base):
            for fn in sorted(files):
                if fn.endswith(("_syn.v", "_syn.sv", ".v")):
                    return os.path.join(dirpath, fn)
    return ""


def find_sdf(dev_root, explicit=""):
    if explicit:
        return explicit if os.path.isabs(explicit) else os.path.join(dev_root, explicit)
    for folder in ("dc", "pt", "synth_runs"):
        base = os.path.join(dev_root, folder)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, files in os.walk(base):
            for fn in sorted(files):
                if fn.endswith(".sdf"):
                    return os.path.join(dirpath, fn)
    return ""


def main(argv=None):
    parser = argparse.ArgumentParser(description="导出验证交付包")
    parser.add_argument("--dev-root", required=True, help="开发框架子系统目录（只读）")
    parser.add_argument("--level", default="plan", choices=LEVELS)
    parser.add_argument("--out", default="handoff", help="包输出根目录")
    parser.add_argument("--tag", default="", help="包序号/标签（缺省按日期）")
    parser.add_argument("--golden", default="", help="可选：golden 数据目录")
    parser.add_argument("--model", default="", help="可选：算法 C 模型目录")
    for flag, _kind, _rel in EXPLICIT_INPUTS:
        parser.add_argument(flag, default="",
                            help="可选：%s 输入（文件或目录，相对 dev-root；"
                                 "导出为独立 kind，向后兼容——不提供即按 known_gaps 登记)"
                                 % flag[2:])
    parser.add_argument("--dut", default="", help="可选：只抽该模块的端口/寄存器/测试要点（模块级验证）")
    parser.add_argument("--netlist", default="", help="signoff 级：网表（相对 dev-root）")
    parser.add_argument("--sdf", default="", help="signoff 级：SDF（相对 dev-root）")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)

    dev_root = os.path.abspath(args.dev_root)
    if not os.path.isdir(dev_root):
        print("dev-root 不存在：%s" % dev_root, file=sys.stderr)
        return 1
    sys_name = os.path.basename(dev_root.rstrip(os.sep))
    today = datetime.datetime.now().strftime("%Y%m%d")
    tag = args.tag or "01"
    pkg_id = "H-%s-%s-%s" % (sys_name, today, tag)
    pkg_dir = os.path.join(args.out, pkg_id)
    if os.path.isdir(pkg_dir) and not args.force:
        print("包已存在：%s（加 --force 覆盖）" % pkg_dir, file=sys.stderr)
        return 1
    if os.path.isdir(pkg_dir):
        shutil.rmtree(pkg_dir)
    os.makedirs(pkg_dir)

    items = []
    all_text = copy_docs(dev_root, pkg_dir, items)
    extracts_dir = os.path.join(pkg_dir, "extracts")
    os.makedirs(extracts_dir, exist_ok=True)

    spec_text = "\n".join(text for rel, text in all_text.items() if "/spec_doc/" in rel)
    if args.dut:
        module_rel = os.path.join("docs", "spec_doc", "%s_spec.md" % args.dut)
        if module_rel in all_text:
            spec_text = all_text[module_rel]
    info_text = "\n".join(text for rel, text in all_text.items() if "/info_input/" in rel)
    ports = parse_ports(spec_text)
    registers = parse_registers(spec_text)
    testpoints = []
    for rel, text in all_text.items():
        if "/spec_doc/" not in rel:
            continue
        if args.dut:
            if os.path.basename(rel) != "%s_spec.md" % args.dut:
                continue
        elif rel == os.path.join("docs", "spec_doc", "%s_spec.md" % sys_name):
            continue
        testpoints.extend(parse_testpoints(text))
    trace_anchors = parse_trace_anchors(info_text)

    def write_json(name, data):
        rel = "extracts/%s.json" % name
        path = os.path.join(pkg_dir, rel)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        add_item(items, pkg_dir, rel, "extract", "extracts/%s.json" % name)

    write_json("ports", ports)
    write_json("registers", registers)
    write_json("testpoints", testpoints)
    write_json("trace_anchors", trace_anchors)

    def copy_tree(src, rel_prefix, kind):
        if not src or not os.path.isdir(src):
            return
        for dirpath, dirnames, files in os.walk(src):
            dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
            for fn in sorted(files):
                full = os.path.join(dirpath, fn)
                sub = os.path.relpath(full, src)
                rel = os.path.join(rel_prefix, sub)
                dst = os.path.join(pkg_dir, rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(full, dst)
                add_item(items, pkg_dir, rel, kind, os.path.join(os.path.basename(src), sub))

    def copy_explicit(src, kind, rel_prefix):
        """显式语义输入：单文件或目录 → docs/<语义>_doc/，kind 独立。"""
        if not src:
            return
        path = src if os.path.isabs(src) else os.path.join(dev_root, src)
        if os.path.isfile(path):
            rel = os.path.join(rel_prefix, os.path.basename(path))
            dst = os.path.join(pkg_dir, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(path, dst)
            add_item(items, pkg_dir, rel, kind, src)
        else:
            copy_tree(path, rel_prefix, kind)

    for flag, kind, rel_prefix in EXPLICIT_INPUTS:
        copy_explicit(getattr(args, kind), kind, rel_prefix)

    if args.level in ("rtl", "signoff"):
        rtl_src = os.path.join(dev_root, "rtl")
        if args.dut:
            # 模块级验证只带该 DUT 的 RTL（及其 include 的 .svh），避免拉入整套子系统。
            for name in sorted(os.listdir(rtl_src)) if os.path.isdir(rtl_src) else []:
                if name in ("%s.sv" % args.dut, "%s.v" % args.dut) or name.endswith(".svh"):
                    rel = os.path.join("rtl", name)
                    dst = os.path.join(pkg_dir, rel)
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    shutil.copy2(os.path.join(rtl_src, name), dst)
                    add_item(items, pkg_dir, rel, "rtl", os.path.join("rtl", name))
        else:
            copy_tree(rtl_src, "rtl", "rtl")
    if args.level == "signoff":
        netlist = find_netlist(dev_root, args.netlist)
        sdf = find_sdf(dev_root, args.sdf)
        os.makedirs(os.path.join(pkg_dir, "netlist"), exist_ok=True)
        if netlist and os.path.isfile(netlist):
            rel = os.path.join("netlist", os.path.basename(netlist))
            shutil.copy2(netlist, os.path.join(pkg_dir, rel))
            add_item(items, pkg_dir, rel, "netlist", os.path.relpath(netlist, dev_root))
        if sdf and os.path.isfile(sdf):
            rel = os.path.join("netlist", os.path.basename(sdf))
            shutil.copy2(sdf, os.path.join(pkg_dir, rel))
            add_item(items, pkg_dir, rel, "sdf", os.path.relpath(sdf, dev_root))
    if args.golden:
        copy_tree(os.path.abspath(args.golden), "golden", "golden")
    if args.model:
        copy_tree(os.path.abspath(args.model), "model", "model")

    # 人读说明
    readme = [
        "# 验证交付包 %s" % pkg_id, "",
        "- 来源：%s（子系统 %s）" % (dev_root, sys_name),
        "- 级别：%s；导出时间：%s" % (args.level, datetime.datetime.now().isoformat(timespec="seconds")),
        "- 内容：docs/（%d 份文档）、extracts/（端口 %d、寄存器 %d、测试要点 %d、追溯锚点 %d）"
        % (sum(1 for i in items if i["kind"] in ("info", "flow", "plan", "spec")),
           len(ports), len(registers), len(testpoints), len(trace_anchors)),
        "- 停点映射：handoff 闸门只在停点 1（plan）/12（rtl）/15（signoff）声明，其余停点不做交付包分档。",
        "- 导入：把整个包复制到验证实例 `input/handoff/<pkg-id>/`，在 `input/<sys>_handoff.yaml` 写 package/manifest_sha256/level/scope/dut。",
        "- 本包只读；不要手改包内文件，改由开发侧重新导出。",
        "",
    ]
    with open(os.path.join(pkg_dir, "README.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(readme))
    conventions = [
        "# 包内文档约定", "",
        "- 文档保留开发框架原目录（info_input/flow_doc/plan_doc/spec_doc）与文件名。",
        "- 输入要点编号 A001…、测试要点编号与来源列原样保留，供验证侧追溯。",
        "- extracts/*.json 是导出器对文档表的只读抽取；验证侧闸门优先读它，缺失时再解析文档。",
        "- 包内不允许软链与包外绝对路径；所有文件在 MANIFEST.yaml items 登记 sha256。",
        "",
    ]
    with open(os.path.join(pkg_dir, "CONVENTIONS.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(conventions))

    manifest = {
        "schema_version": 1,
        "package_id": pkg_id,
        "level": args.level,
        "source": {
            "framework": "asic_verif_agent",
            "sys": sys_name,
            "rule_version": _dev_rule_version(dev_root) or "unknown",
            "dev_root_rel": os.path.relpath(dev_root, os.getcwd()),
            "milestone_state": _dev_milestones(dev_root),
        },
        "produced_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "producer": "asic_verif_agent/tools/handoff_export.py",
        "items": items,
        "extracts": {
            "ports": "extracts/ports.json",
            "registers": "extracts/registers.json",
            "testpoints": "extracts/testpoints.json",
            "trace_anchors": "extracts/trace_anchors.json",
        },
        "required_for": _required_for(args.level),
        "known_gaps": _known_gaps(args.level, netlist="netlist" if args.level == "signoff" else ""),
    }
    manifest_path = os.path.join(pkg_dir, "MANIFEST.yaml")
    with open(manifest_path, "w", encoding="utf-8") as fh:
        yaml.safe_dump(manifest, fh, allow_unicode=True, sort_keys=False)
    # CHECKSUMS
    sums = []
    for item in items:
        sums.append("%s  %s" % (item["sha256"], item["path"]))
    with open(os.path.join(pkg_dir, "CHECKSUMS.sha256"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(sums) + "\n")
    print(pkg_dir)
    return 0


def _required_for(level):
    if level == "plan":
        return [1, 2, 3, 5, 7, 8, 9]
    if level == "rtl":
        return [1, 2, 3, 5, 7, 8, 9, 12, 13]
    return [1, 2, 3, 5, 7, 8, 9, 12, 13, 15, 16]


def _known_gaps(level, netlist=""):
    gaps = []
    if level == "signoff" and not netlist:
        gaps.append("未找到综合网表/SDF：请用 --netlist / --sdf 指定，或在开发框架行 11 完成后重导")
    return gaps


def _dev_rule_version(dev_root):
    try:
        text = read_text(os.path.join(dev_root, "state.json"))
        return json.loads(text).get("position", {}).get("rule_version", "")
    except (OSError, ValueError):
        return ""


def _dev_milestones(dev_root):
    try:
        data = json.loads(read_text(os.path.join(dev_root, "state.json")))
        return {mid: rec.get("time", "") for mid, rec in (data.get("milestones") or {}).items()}
    except (OSError, ValueError):
        return {}


if __name__ == "__main__":
    sys.exit(main())
