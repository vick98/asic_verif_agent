# 作者：vick
# 邮箱：ykun@yk9811.com

"""验证闸门的公共工具：finding、文件读取、表格/锚点解析、裁决号引用核对。"""

import os
import re

from framework.policy import DIRECTIONAL_KINDS

# 裁决号格式（engine 决策入库的唯一格式：D<阶段>-NNN…）。
DECISION_ID = re.compile(r"\bD\d+-\d{3,}\b")


def finding(rule, where, detail, level=None):
    item = {"rule": rule, "where": where, "detail": detail}
    if level:
        item["level"] = level
    return item


def read(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def read_rel(base, rel):
    path = os.path.join(base, rel)
    if not os.path.isfile(path):
        return ""
    return read(path)


def all_tables(text):
    """返回 [(headers, rows), …]；表头是每个表块第一行。"""
    out = []
    block = []
    for line in text.split("\n"):
        s = line.strip()
        if s.startswith("|"):
            if re.match(r"^\|[\s\-:|]+\|$", s):
                continue
            block.append([c.strip().strip("`") for c in s.strip("|").split("|")])
        else:
            if block:
                out.append((block[0], block[1:]))
                block = []
    if block:
        out.append((block[0], block[1:]))
    return out


def table_by_header(text, *required):
    """取表头包含 required 全部字样的第一张表，返回 (headers, rows)。"""
    for headers, rows in all_tables(text):
        if all(any(req in cell for cell in headers) for req in required):
            return headers, rows
    return [], []


def column(headers, *names):
    for index, head in enumerate(headers):
        if any(name in head for name in names):
            return index
    return -1


def cell(row, index):
    return row[index].strip() if 0 <= index < len(row) else ""


def existing(base, rel):
    return os.path.exists(os.path.join(base, rel))


def files_under(base, rel):
    path = os.path.join(base, rel)
    found = []
    if not os.path.isdir(path):
        return found
    for dirpath, dirnames, names in os.walk(path):
        dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
        for fn in sorted(names):
            if fn.endswith(".pyc") or fn == ".gitkeep":
                continue
            found.append(os.path.relpath(os.path.join(dirpath, fn), base).replace(os.sep, "/"))
    return found


def live_decisions(state):
    """存在且未撤回的裁决行（撤回的裁决不再是有效授权，口径同 policy.decision_id）。"""
    out = []
    for rows in (state.get("decisions") or {}).values():
        for row in rows or []:
            if not row.get("withdrawn"):
                out.append(row)
    return out


def cited_decisions(text, state):
    """text 中出现的、存在且未撤回的裁决 id 集合。

    只认整号引用（正文里出现完整的 D<阶段>-NNN），不再用"正文含字母 D"这类
    宽松判断——契约里出现 "DUT" 不等于引用了裁决号。
    """
    live = {row.get("id", "") for row in live_decisions(state)}
    return {did for did in DECISION_ID.findall(text or "") if did in live}


def cited_directional(text, state):
    """text 中引用的、存在且未撤回且为方向/数值类的裁决 id 集合。

    与动作表 decision_id 前提同口径（policy.DIRECTIONAL_KINDS）：只有开发者
    点选入库的方向/数值类裁决可作执行授权，"记录"类不算。
    """
    by_id = {row.get("id", ""): row for row in live_decisions(state)}
    return {did for did in DECISION_ID.findall(text or "")
            if did in by_id and by_id[did].get("kind") in DIRECTIONAL_KINDS}
