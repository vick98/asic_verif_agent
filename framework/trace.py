# 作者：vick
# 邮箱：ykun@yk9811.com

"""验证追溯矩阵：功能点 → 用例 → 覆盖 bin → 运行与覆盖证据。

功能点来自 `vplan_doc/<sys>_vplan.md` 的「功能点清单」表；用例合并
`vplan_doc/<sys>_case_plan.md` 与 `case_iterations/IT-*.yaml`（基础 + 迭代
backlog，方案 §11.3）。"有 case"不再等于闭合：闭合 = 已纳入当前 active 全量
回归（pass、全量口径、case_set 与当前一致）**且**覆盖率证据绑定该回归；
前期允许"待规划/进行中"，最终签核只有运行与覆盖证据齐才闭合或有效豁免。
"""

import os
import re

from framework.mdtable import table_rows
from framework.gates.docs import load_chapter_model
from framework.engine.runs import case_set_digest, latest_full_regression

VP_ID = re.compile(r"VP-[A-Za-z0-9_]+-\d{3}")
CASE_ID = re.compile(r"CASE-[A-Za-z0-9_]+-\d{3}(?:-\d+)?")


def _read(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def _section(text, keyword):
    parts = re.split(r"(?m)^##\s+", text)
    for part in parts[1:]:
        lines = part.split("\n")
        title = re.sub(r"^§?\s*\d+\s*[.、]?\s*", "", lines[0].strip())
        if keyword in title:
            return "\n".join(lines[1:])
    return ""


def _table(body, first_cell):
    rows = table_rows(body)
    for index, row in enumerate(rows):
        if row and row[0] == first_cell:
            return rows[index + 1:]
    return []


class TraceMatrix:
    def __init__(self, sys_root, state=None):
        self.root = sys_root
        self.state = state or {}
        self.name = os.path.basename(os.path.abspath(sys_root).rstrip(os.sep))
        self.points = self._points()
        self.cases = self._cases()
        self.result = self._latest_result()

    def _points(self):
        path = os.path.join(self.root, "vplan_doc", "%s_vplan.md" % self.name)
        if not os.path.isfile(path):
            return []
        body = _section(_read(path), "功能点清单")
        rows = _table(body, "VP-ID")
        out = []
        for row in rows:
            match = VP_ID.search(" ".join(row))
            if not match:
                continue
            out.append({"id": match.group(0), "source": row[2] if len(row) > 2 else "",
                        "module": row[3] if len(row) > 3 else "",
                        "bin": row[7] if len(row) > 7 else ""})
        return out

    def _cases(self):
        """基础（case_plan）+ 迭代（case_iterations/IT-*.yaml）用例合并。"""
        out = []
        path = os.path.join(self.root, "vplan_doc", "%s_case_plan.md" % self.name)
        if os.path.isfile(path):
            body = _section(_read(path), "用例规划")
            for row in _table(body, "CASE-ID"):
                cid = CASE_ID.search(" ".join(row))
                if not cid:
                    continue
                out.append({"id": cid.group(0), "point": row[1] if len(row) > 1 else "",
                            "bin": row[7] if len(row) > 7 else "",
                            "status": row[10] if len(row) > 10 else ""})
        it_dir = os.path.join(self.root, "case_iterations")
        if os.path.isdir(it_dir):
            import yaml
            for fn in sorted(os.listdir(it_dir)):
                if not fn.endswith(".yaml"):
                    continue
                try:
                    with open(os.path.join(it_dir, fn), encoding="utf-8") as fh:
                        data = yaml.safe_load(fh) or {}
                except (OSError, UnicodeDecodeError, yaml.YAMLError):
                    continue
                entries = data.get("cases") if isinstance(data, dict) else data
                for item in entries or []:
                    if not isinstance(item, dict):
                        continue
                    match = CASE_ID.search(" ".join(str(v) for v in item.values()))
                    if match:
                        out.append({"id": match.group(0),
                                    "point": str(item.get("point") or item.get("vp") or ""),
                                    "bin": str(item.get("bin") or ""),
                                    "status": str(item.get("tier") or "iteration")})
        return out

    def _latest_result(self):
        return latest_full_regression(self.state)

    def _repo_root(self):
        return os.path.dirname(os.path.abspath(self.root).rstrip(os.sep))

    def _run_ok(self):
        """当前 active 全量回归证据：pass、全量口径、case_set 与当前一致。"""
        run = self.result
        if not run:
            return False, "无当前全量回归运行记录"
        if run.get("status") != "pass":
            return False, "最近全量回归未全 PASS（%s）" % run.get("id")
        if not (run.get("checks") or {}).get("full_regression"):
            return False, "最近全量回归未达全量口径"
        if (run.get("scope") or {}).get("case_set") != case_set_digest(self._repo_root(), self.name):
            return False, "active 用例集已变更，回归需重跑"
        return True, ""

    def _cov_ok(self):
        """覆盖率证据绑定当前回归：pass、based_on_sim、case_set 一致。"""
        run = self.result
        if not run:
            return False, "无全量回归，覆盖率无绑定对象"
        cov = None
        for item in reversed(self.state.get("runs") or []):
            if item.get("capability") == "coverage":
                cov = item
                break
        if cov is None:
            return False, "无覆盖率运行记录"
        if cov.get("status") != "pass":
            return False, "覆盖率运行未 pass（%s）" % cov.get("id")
        scope = cov.get("scope") or {}
        if str(scope.get("based_on_sim") or "") != (run.get("id") or ""):
            return False, "覆盖率 %s 未绑定当前回归 %s" % (cov.get("id"), run.get("id"))
        if scope.get("case_set") != case_set_digest(self._repo_root(), self.name):
            return False, "覆盖率的 active 用例集与当前不一致"
        return True, ""

    def rows(self):
        by_point = {}
        for case in self.cases:
            for pid in re.split(r"[\s、,，;；/]+", case["point"]):
                pid = pid.strip()
                if pid:
                    by_point.setdefault(pid, []).append(case)
        run_ok, why = self._run_ok()
        cov_ok, cov_why = self._cov_ok()
        rows = []
        for point in self.points:
            cases = by_point.get(point["id"], [])
            if not cases:
                status, brk = "待规划", "backlog 未规划或无基础用例"
            elif run_ok and cov_ok:
                status, brk = "闭合", ""
            elif run_ok:
                status, brk = "进行中（缺覆盖率证据）", cov_why
            else:
                status, brk = "进行中", why
            rows.append({
                "point": point["id"],
                "source": point["source"],
                "module": point["module"],
                "cases": "、".join(case["id"] for case in cases) or "—",
                "bins": "、".join(filter(None, [point["bin"]] + [c["bin"] for c in cases])) or "—",
                "result": (self.result or {}).get("id", "未回归"),
                "status": status,
                "break": brk,
            })
        return rows

    def as_dict(self):
        return {"sys": self.name, "points": len(self.rows()), "rows": self.rows()}

    def markdown(self):
        """按章节模型渲染完整生成物，生成后可直接接受 docs/trace 闸门。"""
        rows = self.rows()
        model = load_chapter_model()
        entry = next(item for item in model["documents"] if item.get("id") == "trace_matrix")
        chapters = list(entry["chapters"])
        columns = list(model["columns"]["追溯矩阵"])
        values = {
            "功能点": "point", "来源": "source", "用例": "cases", "覆盖 bin": "bins",
            "最近结果": "result", "状态": "status", "断点": "break",
        }
        lines = [
            "# %s 功能点追溯矩阵" % self.name, "",
            "> **生成物，请勿手改**：由 `TraceMatrix` 从验证计划、用例规划与运行记录渲染。",
            "> 重生成：`python3 script/framework.py trace %s --write`" % self.name, "",
            "## 2 %s" % chapters[0], "",
            "行 = 功能点；运行与覆盖证据按当前 active 全量回归与绑定的覆盖率记录判定；"
            "状态为闭合、进行中、待规划、豁免（D 号）或缺口。", "",
            "## 3 %s" % chapters[1], "",
            "| %s |" % " | ".join(columns),
            "|%s|" % "|".join("---" for _ in columns),
        ]
        for row in rows:
            lines.append("| %s |" % " | ".join(str(row[values[name]]) for name in columns))
        gaps = [row for row in rows if row["status"] not in ("闭合",)]
        lines += ["", "## 4 %s" % chapters[2], ""]
        if gaps:
            lines += ["- %s：%s" % (row["point"], row["break"] or "待补用例/证据") for row in gaps]
        else:
            lines.append("无缺口；共 %d 个功能点。" % len(rows))
        waivers = [row for row in rows if "豁免" in row["status"]]
        lines += ["", "## 5 %s" % chapters[3], ""]
        if waivers:
            lines += ["- %s：%s" % (row["point"], row["status"]) for row in waivers]
        else:
            lines.append("无豁免。")
        return "\n".join(lines) + "\n"
