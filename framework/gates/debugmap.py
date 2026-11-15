# 作者：vick
# 邮箱：ykun@yk9811.com

"""平台代码说明书/调试地图闸门（DM1–DM6）。

DM1 源文件都有说明书行；DM2 锚点双向一致；DM3 规格/符号引用存在；
DM4 功能点/覆盖 bin 有调试入口；DM5 分诊树覆盖八类归属；DM6 地图新鲜。
"""

import os
import re

from framework.gates.common import files_under, finding, read, read_rel

SIDES = ("rtl", "refm", "env", "tb", "spec", "constraint", "golden", "vplan")
ANCHOR_KINDS = ("CHECK-ID", "CASE-ID", "RAND-ID", "COV-ID")


def _platforms(base):
    tb = os.path.join(base, "testbench")
    if not os.path.isdir(tb):
        return []
    return [name for name in sorted(os.listdir(tb))
            if os.path.isdir(os.path.join(tb, name))
            and any(fn.endswith("_tb_pkg.sv") for fn in os.listdir(os.path.join(tb, name)))]


def scan(root, name, stop, state, base):
    rel = "debug_doc/%s_tb_debug_map.md" % name
    text = read_rel(base, rel)
    findings = []
    if not text:
        return [finding("DM1", rel, "缺少平台代码说明书/调试地图 %s" % rel)]
    platforms = _platforms(base)
    if not platforms:
        return [finding("DM1", "testbench/", "没有平台，无法核对说明书")]
    dut = platforms[0]
    files = [fn for fn in files_under(base, "testbench/%s" % dut)
             if fn.endswith((".sv", ".svh", ".v"))]
    # DM1：每个源文件在说明书有行
    for fn in files:
        base_name = os.path.basename(fn)
        if base_name not in text and fn not in text:
            findings.append(finding("DM1", rel, "平台源文件未在说明书中登记：%s" % fn))
    # DM2：锚点双向一致
    code_anchors = {}
    for fn in files:
        body = read(os.path.join(base, fn))
        for kind in ANCHOR_KINDS:
            for value in re.findall(r"//\s*%s\s*:\s*([^\n]+)" % kind, body):
                code_anchors.setdefault(kind, set()).add(value.strip())
    for kind, values in code_anchors.items():
        for value in values:
            if value not in text:
                findings.append(finding("DM2", rel, "代码锚点 %s: %s 未在说明书出现" % (kind, value)))
    # DM3：说明书引用的源文件存在
    for path in re.findall(r"testbench/[\w./-]+\.(?:svh|sv|v)\b", text):
        if not os.path.exists(os.path.join(base, path)):
            findings.append(finding("DM3", rel, "说明书引用的源文件不存在：%s" % path))
    # DM4：功能点/覆盖 bin 有调试入口
    for pid in re.findall(r"VP-[A-Za-z0-9_]+-\d{3}", read_rel(base, "vplan_doc/%s_vplan.md" % name)):
        if pid not in text:
            findings.append(finding("DM4", rel, "功能点 %s 没有调试入口行" % pid))
    # DM5：分诊树八类归属
    for side in SIDES:
        if side not in text:
            findings.append(finding("DM5", rel, "分诊树缺归属 %s" % side))
    # DM6：地图新鲜（任一平台文件晚于地图即需更新）
    map_path = os.path.join(base, rel)
    if os.path.isfile(map_path):
        map_mtime = os.path.getmtime(map_path)
        for fn in files:
            if os.path.getmtime(os.path.join(base, fn)) > map_mtime + 1:
                findings.append(finding("DM6", rel, "平台源文件比说明书新，需更新：%s" % fn))
                break
    return findings
