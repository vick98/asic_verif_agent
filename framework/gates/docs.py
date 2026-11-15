# 作者：vick
# 邮箱：ykun@yk9811.com

"""验证产物文档的载体与章节闸门。

章节名唯一来源是 `framework/templates/chapters.yaml` 的 `documents:`；
每份文档用 `folder` + `match`（文件名正则）选择章节集合，`stop_min/stop_max`
决定它在哪些停点被检查。列校验只认 `columns:` 里登记的表。
"""

import os
import re

from framework.flow import cached_yaml
from framework.paths import project_root

H2 = re.compile(r"^##\s+(.+?)\s*$", re.M)
NUM = re.compile(r"^§?\s*\d+\s*[\.、]?\s*(.*)$")
PROCESS = re.compile(r"待裁决|自审记录|变更说明|遗留问题|下一步")
MARK = re.compile(r"mark:|@@")
SECTION1 = re.compile(r"^##\s+§?\s*1(?!\d)", re.M)

# 占位串的唯一来源：new-doc 写 PLACEHOLDER_TEXT，S2 的豁免与 S7 的判定都读
# PLACEHOLDER_MARKERS。别处不要再另写这些字面量。
PLACEHOLDER_TEXT = "待填写。"
PLACEHOLDER_MARKERS = ("待填写", "待设计", "TODO", "TBD")

# S8 的必填章节占位判定：在 PLACEHOLDER_MARKERS 之上加“待补/待填”
# （“待填”已覆盖“待填写”，这里只为语义显式）。只用于 S8，不改 S2/S7 口径。
CHAPTER_PLACEHOLDER_MARKERS = PLACEHOLDER_MARKERS + ("待补", "待填")

# 「待确认」标注：同一行要带一个仍打开的问题号，两种括号都认。
CONFIRM_MARK = "待确认"
CONFIRM_REF = re.compile(r"[〔\[]\s*(I\d{3})\s*[〕\]]")

CHAPTERS_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "framework", "templates", "chapters.yaml",
)


def chapters_path():
    """chapters.yaml 的绝对路径；优先读 ADF_ROOT 下的那份。"""
    candidate = os.path.join(project_root(), "framework", "templates", "chapters.yaml")
    if os.path.isfile(candidate):
        return candidate
    return CHAPTERS_PATH


def load_chapter_model():
    return cached_yaml(chapters_path())


def _doc_entry(rel, stop_id):
    """按目录/文件名/停点范围选出文档条目；没有匹配返回 None。"""
    parts = rel.replace(os.sep, "/").split("/")
    folder = parts[0]
    name = parts[-1]
    chosen = None
    for doc in load_chapter_model()["documents"]:
        if doc["folder"] != folder:
            continue
        pattern = doc.get("match")
        if pattern and not re.search(pattern, name):
            continue
        if stop_id < doc.get("stop_min", 1):
            continue
        if doc.get("stop_max") and stop_id > doc["stop_max"]:
            continue
        chosen = doc
    return chosen


def expected_chapters(rel, stop_id, text="", sys_name=""):
    entry = _doc_entry(rel, stop_id)
    return list((entry or {}).get("chapters") or [])


def titles(text):
    out = []
    for raw in H2.findall(text):
        raw = raw.strip().strip("*`_ ")
        m = NUM.match(raw)
        if m and m.group(1):
            raw = m.group(1).strip()
        out.append(raw)
    return out


def check_bloat(text, where):
    findings = []
    head = []
    for line in text.split("\n"):
        if line.startswith("## "):
            break
        head.append(line)
    between = head[1:]
    tables = [ln for ln in between if ln.strip().startswith("|")]
    prose = [ln for ln in between if ln.strip() and not ln.strip().startswith("|")]
    if tables:
        findings.append({"rule": "P1", "where": where, "detail": "标题与正文之间有表格"})
    if len(prose) > 2:
        findings.append({"rule": "P1", "where": where, "detail": "标题与正文之间的简介超过一句"})
    if SECTION1.search(text):
        findings.append({"rule": "S3", "where": where, "detail": "产物出现第 1 节，正文应从第 2 节起"})
    for i, line in enumerate(text.split("\n"), 1):
        if MARK.search(line):
            findings.append({"rule": "K1", "where": where, "detail": "第 %d 行仍有走查标记" % i})
        elif line.startswith("#") and PROCESS.search(line):
            findings.append({"rule": "P2", "where": where, "detail": "标题含过程字样：%s" % line.strip()[:40]})
        elif PROCESS.search(line):
            findings.append({"rule": "P2", "where": where,
                             "detail": "第 %d 行正文含过程话：%s" % (i, line.strip()[:60])})
    return findings


def _is_placeholder(line):
    return any(marker in line for marker in PLACEHOLDER_MARKERS)


def _lead_lines(text):
    """第 1 个 `##` 标题之前的行（标题行本身不算简介）。"""
    head = []
    for line in text.split("\n"):
        if re.match(r"^##\s+", line):
            break
        head.append(line)
    if head and head[0].lstrip().startswith("#"):
        head = head[1:]
    return head


def check_placeholders(text, where):
    """S7：章节正文仍是占位（开篇简介也纳入）。"""
    findings = []
    if any(_is_placeholder(line) for line in _lead_lines(text)):
        findings.append({"rule": "S7", "where": where,
                         "detail": "标题与第 1 章之间的简介仍是占位"})
    for name, body in _section_bodies(text):
        if any(_is_placeholder(line) for line in body.split("\n")):
            findings.append({"rule": "S7", "where": where,
                             "detail": "%s 正文仍是占位" % name})
    return findings


def pending_confirmations(text):
    """文本里所有含「待确认」标注的行（原样保留），供引擎在里程碑确认时给原因。"""
    return [line for line in text.splitlines() if CONFIRM_MARK in line]


def _open_problem_ids(state):
    ids = set()
    for item in (state or {}).get("problems") or []:
        if item.get("open", True):
            ids.add(str(item.get("id") or ""))
    return ids


def check_pending_confirmations(text, where, state):
    """U1：每处「待确认」标注的同一行要带一个仍打开的问题号（〔I003〕或 [I003]）。"""
    open_ids = _open_problem_ids(state)
    findings = []
    for lineno, line in enumerate(text.split("\n"), 1):
        if CONFIRM_MARK not in line:
            continue
        if any(pid in open_ids for pid in CONFIRM_REF.findall(line)):
            continue
        findings.append({
            "rule": "U1", "where": where,
            "detail": "第 %d 行待确认标注缺仍打开的问题号（形如 〔I003〕）：%s"
                      % (lineno, line.strip()[:60]),
        })
    return findings


def check_chapters(text, where, stop_id, sys_name=""):
    expected = expected_chapters(where, stop_id, text, sys_name)
    if not expected:
        return []
    found = titles(text)
    findings = []
    missing = [name for name in expected if name not in found]
    if missing:
        findings.append({
            "rule": "S1",
            "where": where,
            "detail": "缺章节：%s" % "、".join(missing),
        })
    want_order = [name for name in expected if name in found]
    got_order = [name for name in found if name in want_order]
    extra = [name for name in found if name not in expected]
    if extra:
        findings.append({
            "rule": "S1", "where": where,
            "detail": "存在章节模型未声明的章节：%s" % "、".join(extra),
        })
    if want_order != got_order:
        findings.append({
            "rule": "S1",
            "where": where,
            "detail": "章节顺序应为 %s" % "、".join(want_order),
        })
    for name, body in _section_bodies(text):
        real = [ln for ln in body.split("\n") if ln.strip() and not _is_placeholder(ln)]
        if name in expected and not real:
            findings.append({"rule": "S2", "where": where, "detail": "%s 正文为空" % name})
        if len(real) > 120:
            findings.append({"rule": "P4", "where": where, "detail": "%s 超过 120 行" % name})
    if where.endswith(("_trace_matrix.md", "_verif_signoff.md")):
        if "生成物，请勿手改" not in text:
            findings.append({"rule": "G1", "where": where, "detail": "生成物缺“生成物，请勿手改”标记"})
        if "重生成" not in text:
            findings.append({"rule": "G1", "where": where, "detail": "生成物缺重生成命令"})
    findings.extend(check_chapter_placeholder(text, where, stop_id, sys_name))
    findings.extend(check_columns(text, where))
    return findings


def _columns():
    return load_chapter_model().get("columns") or {}


def _table_headers(text):
    """每个 markdown 表块的表头（第一行）单元格列表。"""
    headers = []
    block = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("|"):
            if re.match(r"^\|[\s\-:|]+\|$", s):
                continue
            block.append([cell.strip().strip("`") for cell in s.strip("|").split("|")])
        elif block:
            headers.append(block[0])
            block = []
    if block:
        headers.append(block[0])
    return headers


def check_columns(text, where):
    """S6：登记过的表，表头列名、数量与顺序必须与 chapters.yaml 完全一致。

    表的识别只看表头第一列（如「VP-ID」「名字」「R-ID」），不按章节标题找表——
    同一张表可能写在任意小节下。
    """
    columns = _columns()
    findings = []
    for headers in _table_headers(text):
        if not headers:
            continue
        candidates = [list(req) for req in columns.values()
                      if list(req) and headers[:1] == list(req)[:1]]
        if not candidates:
            continue
        required = max(candidates, key=len)
        if headers != required:
            findings.append({
                "rule": "S6",
                "where": where,
                "detail": "表「%s」列及顺序应严格为 %s" % (headers[0], "、".join(required)),
            })
    return findings


def _section_bodies(text):
    parts = re.split(r"(?m)^##\s+", text)
    out = []
    for part in parts[1:]:
        lines = part.split("\n")
        title = lines[0].strip()
        title = re.sub(r"^§?\s*\d+\s*[\.、]?\s*", "", title)
        out.append((title, "\n".join(lines[1:])))
    return out


def _tables_without_data(body):
    """表块只有表头、没有数据行时，返回这些表头行（S8 的“空表”占位判定）。"""
    empty = []
    block = []
    for line in body.splitlines():
        s = line.strip()
        if s.startswith("|"):
            if re.match(r"^\|[\s\-:|]+\|$", s):
                continue
            block.append(s)
        elif block:
            if len(block) == 1:
                empty.append(block[0])
            block = []
    if len(block) == 1:
        empty.append(block[0])
    return empty


def check_chapter_placeholder(text, where, stop_id, sys_name=""):
    """S8：必填章节存在且非占位——正文匹配 TODO/TBD/待补/待填，或该章的表只有表头
    没有数据行。detail 带章节路径（文档相对路径 + 章节名），可直接定位补写。
    行 1/2/3/9 共用的 docs 闸门检查，专治“写了壳没写肉”。"""
    expected = expected_chapters(where, stop_id, text, sys_name)
    if not expected:
        return []
    findings = []
    for name, body in _section_bodies(text):
        if name not in expected:
            continue
        if any(marker in line for line in body.split("\n")
               for marker in CHAPTER_PLACEHOLDER_MARKERS):
            findings.append({"rule": "S8", "where": where,
                             "detail": "必填章节「%s」正文仍是占位（%s §%s）" % (name, where, name)})
            continue
        if _tables_without_data(body):
            findings.append({"rule": "S8", "where": where,
                             "detail": "必填章节「%s」的表格没有数据行（%s §%s）" % (name, where, name)})
    return findings


def scan_docs(sys_root, stop_id, state=None):
    """docs 闸门全部检查。传 state 时做 U1（「待确认」标注要带仍打开的问题号）。"""
    from framework.gates.products import doc_texts, sys_name_of
    findings = []
    docs = doc_texts(sys_root)
    for rel, text in sorted(docs.items()):
        findings.extend(check_bloat(text, rel))
        findings.extend(check_placeholders(text, rel))
        if state is not None:
            findings.extend(check_pending_confirmations(text, rel, state))
        findings.extend(check_chapters(text, rel, stop_id, sys_name_of(sys_root)))
    findings.extend(_dupes(docs))
    return findings


def _dupes(docs):
    seen = {}
    findings = []
    for rel, text in sorted(docs.items()):
        local = {}
        for line in text.split("\n"):
            s = line.strip()
            if len(s) < 24 or s.startswith("|") or s.startswith("#"):
                continue
            local[s] = local.get(s, 0) + 1
            prev = seen.get(s)
            if prev and prev != rel:
                findings.append({"rule": "P6", "where": rel, "detail": "与 %s 重复：%s" % (prev, s[:40])})
            elif s not in seen:
                seen[s] = rel
        for s, n in local.items():
            if n > 1:
                findings.append({"rule": "P5", "where": rel, "detail": "档内重复：%s" % s[:40]})
    return findings
