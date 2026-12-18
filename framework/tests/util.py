# 作者：vick
# 邮箱：ykun@yk9811.com

"""测试隔离：把框架根复制到临时目录并设 ADF_ROOT，测试读写都落在副本上。"""

import json
import os
import shutil
import tempfile
import unittest

# "locks" 只跳过仓库根的活动写权限台账（locks/registry.json）：测试副本里的锁
# 台账必须从空表开始，否则活动台账里的授权（如主持者当前在途的派工锁）会被
# 原样带进副本，让 LockRegistry 并发/冲突测试随现场状态漂移。
_SKIP_DIRS = {".git", "work", "lint", "coverage", "gls", "__pycache__", "_research", "locks"}
AUTHOR = "author-01"
REVIEWER = "reviewer-02"
REVIEW_REPORT_TABLE = (
    "## 发现与处置\n\n"
    "| 发现编号 | 级别 | 位置 | 建议 | 处置 |\n"
    "|---|---|---|---|---|\n"
    "| F1 | 提示 | 全文 | 无 | 已确认并记录 |\n"
)


def checkout_root():
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _ignore(directory, names):
    skipped = []
    at_root = os.path.abspath(directory) == checkout_root()
    for name in names:
        path = os.path.join(directory, name)
        if name in _SKIP_DIRS and os.path.isdir(path):
            skipped.append(name)
        elif at_root and os.path.isfile(os.path.join(path, "state.json")):
            skipped.append(name)
        elif name.endswith(".pyc"):
            skipped.append(name)
    return skipped


def copy_repo():
    parent = tempfile.mkdtemp(prefix="uvm-verif-test-")
    dest = os.path.join(parent, "repo")
    shutil.copytree(checkout_root(), dest, ignore=_ignore)
    with open(os.path.join(dest, "toolchain", "active"), "w", encoding="utf-8") as fh:
        fh.write("local_verif\n")
    return parent, dest


class RepoTest(unittest.TestCase):
    def setUp(self):
        self._parent = None
        self.root = None

    def copy(self):
        if self.root:
            return self.root
        self._parent, self.root = copy_repo()
        self._old_root = os.environ.get("ADF_ROOT")
        self._old_uvf_root = os.environ.get("UVF_ROOT")
        # UVF_ROOT 优先级更高，必须一并清掉，否则外部导出会旁路副本隔离
        os.environ.pop("UVF_ROOT", None)
        os.environ["ADF_ROOT"] = self.root
        import framework.flow as flow
        flow._YAML_CACHE.clear()
        return self.root

    def tearDown(self):
        if self._parent:
            os.environ.pop("ADF_ROOT", None)
            os.environ.pop("UVF_ROOT", None)
            if self._old_uvf_root is not None:
                os.environ["UVF_ROOT"] = self._old_uvf_root
            if self._old_root is not None:
                os.environ["ADF_ROOT"] = self._old_root
            shutil.rmtree(self._parent, ignore_errors=True)
            self._parent = None
            self.root = None


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def doc(title, chapters, intro="本文是验收测试用产物。"):
    lines = ["# %s" % title, "", intro, ""]
    for index, (name, body) in enumerate(chapters, 2):
        lines.extend(["## %d. %s" % (index, name), "", body, ""])
    return "\n".join(lines)


def review_report(root, name, sid, report=""):
    write(os.path.join(root, name, "report", "row%d_review.md" % sid),
          report or ("# 行 %d 独立审查报告\n\n%s" % (sid, REVIEW_REPORT_TABLE)))
    return "report/row%d_review.md" % sid


def make_handoff(root, name, level="plan", dut="demo_dut", broken=False):
    """在验证实例 input/ 下造一个最小交付包（测试用）。"""
    pkg_id = "H-demo-20260101-01"
    pkg = os.path.join(root, name, "input", "handoff", pkg_id)
    files = {
        "docs/info_input/demo_info_overview.md": "# 信息总览\n\n## 2. 输入文档\n\n| 编号 | 文件 | 要点 | 可信度 | 备注 |\n|---|---|---|---|---|\n| A001 | spec | 功能 | 强约束 | |\n",
        "docs/flow_doc/demo_flow.md": "# 处理流程\n\n## 2. 节点表\n\n| 数据节点 | 对应步骤 | 来源 |\n|---|---|---|\n| n1 | s1 | A001 |\n",
        "docs/plan_doc/demo_plan.md": "# 系统方案\n\n## 2. 模块划分\n\n| 模块名 | 模块类型 | 来源 |\n|---|---|---|\n| demo_dut | leaf | A001 |\n",
        "docs/spec_doc/demo_spec.md": "# 子系统规格\n\n## 2. 端口表\n\n| 名字 | 方向 | 位宽 | 时钟域 | 说明 | 来源 |\n|---|---|---|---|---|---|\n| clk | input | 1 | clk | 时钟 | A001 |\n",
        "extracts/ports.json": json.dumps([{"name": "clk", "direction": "input", "width": "1", "clock": "clk", "description": "时钟"}], ensure_ascii=False),
        "extracts/registers.json": "[]",
        "extracts/testpoints.json": "[]",
        "extracts/trace_anchors.json": "[]",
    }
    if level in ("rtl", "signoff"):
        files["rtl/demo_top.sv"] = "module demo_top; endmodule\n"
    if level == "signoff":
        files["netlist/demo_top_syn.v"] = "module demo_top; endmodule\n"
        files["netlist/demo_top.sdf"] = "(DELAYFILE)\n"
    items = []
    import hashlib
    def kind_of(rel):
        if rel.startswith("docs/info_input/"):
            return "info"
        if rel.startswith("docs/flow_doc/"):
            return "flow"
        if rel.startswith("docs/plan_doc/"):
            return "plan"
        if rel.startswith("docs/spec_doc/"):
            return "spec"
        if rel.startswith("rtl/"):
            return "rtl"
        if rel.endswith(".sdf"):
            return "sdf"
        if rel.startswith("netlist/"):
            return "netlist"
        return "extract"
    for rel, text in files.items():
        path = os.path.join(pkg, rel)
        write(path, text)
        items.append({"kind": kind_of(rel), "path": rel,
                      "sha256": hashlib.sha256(text.encode()).hexdigest(),
                      "size": len(text.encode())})
    if broken:
        write(os.path.join(pkg, "docs/spec_doc/demo_spec.md"), "# 被篡改\n")
    # 六类输入语义组（handoff 闸门 INPUT_GROUPS）：缺的组按组名显式登记为已知缺口
    # （方案 §6.1：六类输入齐备或明确缺失）。测试包只交付 info/flow/plan/spec；
    # 接口资料由 ports.json（非空）替代；算法与寄存器资料未交付（registers.json
    # 为空），按组名登记 known_gaps。
    known_gaps = ["算法文档", "寄存器资料"]
    manifest = {
        "schema_version": 1,
        "package_id": pkg_id,
        "level": level,
        "source": {"framework": "asic_verif_agent", "sys": "demo", "rule_version": "test"},
        "produced_at": "2026-01-01T00:00:00",
        "producer": "test",
        "items": items,
        "extracts": {"ports": "extracts/ports.json", "registers": "extracts/registers.json",
                     "testpoints": "extracts/testpoints.json",
                     "trace_anchors": "extracts/trace_anchors.json"},
        "required_for": [1],
        "known_gaps": known_gaps,
    }
    import yaml
    write(os.path.join(pkg, "MANIFEST.yaml"), yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False))
    spec = {"package": "handoff/%s" % pkg_id, "manifest_sha256": "x",
            "level": level, "scope": "module", "dut": dut}
    write(os.path.join(root, name, "input", "%s_handoff.yaml" % name),
          yaml.safe_dump(spec, allow_unicode=True, sort_keys=False))
    return pkg_id
