# 作者：vick
# 邮箱：ykun@yk9811.com

"""CLI 层修复回归：交付包导入防路径穿越、check 停点由模型推导、item --kind 动态化。

覆盖审查项：
① MANIFEST package_id="../../evil" 的包被拒，evil 目录不被创建、已有文件不被删；
② 合法包经 CLI import 成功落位 input/handoff/<pkg_id>/，且 package check 通过；
③ package check 的检查停点集与 flow 模型（gates 含 handoff 的停点）推导一致；
④ item --kind 的 choices 跟随引擎 ITEM_KINDS：缺陷能解析，综合优化被拒。
"""

import hashlib
import importlib.util
import os
import shutil
import subprocess
import sys
import unittest

import yaml

from framework.tests import util as test_util
from framework.tests.util import RepoTest, write

_CLI_MODULE = None


def _cli():
    """把 script/framework.py 当模块加载（解析层面测试用；进程内只加载一次）。"""
    global _CLI_MODULE
    if _CLI_MODULE is None:
        spec = importlib.util.spec_from_file_location(
            "framework_fix_cli_entry",
            os.path.join(test_util.checkout_root(), "script", "framework.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _CLI_MODULE = module
    return _CLI_MODULE


def _env(root):
    """子进程环境：副本仓库隔离——两个数据根变量都不得指向副本之外。"""
    env = dict(os.environ)
    env.pop("UVF_ROOT", None)
    env["ADF_ROOT"] = root
    return env


def _run_cli(root, *argv):
    return subprocess.run([sys.executable, "script/framework.py"] + list(argv),
                          cwd=root, env=_env(root), capture_output=True, text=True)


def _make_manifest(src, pkg_id, level="plan"):
    """在 src 造一个最小交付包（MANIFEST.yaml + 一个登记文件）。"""
    rel = "docs/plan_doc/demo_plan.md"
    text = "# 系统方案\n\n## 2. 模块划分\n\n| 模块名 | 模块类型 | 来源 |\n|---|---|---|\n| demo_dut | leaf | A001 |\n"
    write(os.path.join(src, rel), text)
    manifest = {
        "schema_version": 1,
        "package_id": pkg_id,
        "level": level,
        "source": {"framework": "asic_verif_agent", "sys": "demo",
                   "rule_version": "test"},
        "produced_at": "2026-01-01T00:00:00",
        "producer": "test",
        "items": [{"kind": "plan", "path": rel,
                   "sha256": hashlib.sha256(text.encode()).hexdigest(),
                   "size": len(text.encode())}],
        "required_for": [1],
        "known_gaps": [],
    }
    write(os.path.join(src, "MANIFEST.yaml"),
          yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False))


class FixCliTest(RepoTest):
    def setUp(self):
        super().setUp()
        # 数据根改 UVF_ROOT 优先（兼容 ADF_ROOT）；隔离环境里两个都不许指向外头。
        self._old_uvf = os.environ.pop("UVF_ROOT", None)

    def tearDown(self):
        super().tearDown()
        if self._old_uvf is not None:
            os.environ["UVF_ROOT"] = self._old_uvf

    def test_import_rejects_traversal_package_id(self):
        root = self.copy()
        from framework.state import init_sys
        init_sys(root, "demo")
        src = os.path.join(root, "_pkg_src", "evil-pkg")
        _make_manifest(src, "../../evil")
        # 金丝雀：老代码会把 dst=rmtree 掉，这里若有文件躺在落点上必须原样保留。
        canary = os.path.join(root, "demo", "evil", "canary.txt")
        write(canary, "别删我")
        proc = _run_cli(root, "package", "demo", "import", "--package", src)
        self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("MANIFEST package_id 非法", proc.stdout + proc.stderr)
        # 落点（../../evil → demo/evil）只留金丝雀：目录没被删、包内容没被复制进来。
        self.assertEqual(os.listdir(os.path.join(root, "demo", "evil")), ["canary.txt"])
        for escaped in (os.path.join(root, "evil"),
                        os.path.join(root, "demo", "input", "handoff", "evil")):
            self.assertFalse(os.path.exists(escaped), escaped)
        self.assertTrue(os.path.isfile(canary))
        # 导入声明与包目录都不能出现：拒绝发生在任何文件操作之前。
        self.assertFalse(os.path.exists(
            os.path.join(root, "demo", "input", "demo_handoff.yaml")))
        handoff_dir = os.path.join(root, "demo", "input", "handoff")
        self.assertFalse(os.path.exists(handoff_dir) and os.listdir(handoff_dir),
                         "input/handoff 应保持为空")

    def test_import_rejects_dotdot_even_though_charset_allows_it(self):
        # 双保险的第二层："." 都在合法字符集里，".." 靠 commonpath 断言挡住。
        root = self.copy()
        from framework.state import init_sys
        init_sys(root, "demo")
        src = os.path.join(root, "_pkg_src", "dotdot-pkg")
        _make_manifest(src, "..")
        proc = _run_cli(root, "package", "demo", "import", "--package", src)
        self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("MANIFEST package_id 非法", proc.stdout + proc.stderr)
        self.assertFalse(os.path.exists(
            os.path.join(root, "demo", "input", "demo_handoff.yaml")))

    def test_valid_package_import_and_check(self):
        root = self.copy()
        from framework.state import init_sys
        init_sys(root, "demo")
        pkg_id = test_util.make_handoff(root, "demo", "plan")
        pkg = os.path.join(root, "demo", "input", "handoff", pkg_id)
        # 把现成合法包搬到实例外当导入源，清掉现场，让 CLI import 走完整路径。
        src = os.path.join(root, "_pkg_src", pkg_id)
        shutil.copytree(pkg, src)
        os.remove(os.path.join(root, "demo", "input", "demo_handoff.yaml"))
        shutil.rmtree(pkg)
        proc = _run_cli(root, "package", "demo", "import", "--package", src)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("已导入", proc.stdout)
        self.assertIn(pkg_id, proc.stdout)
        self.assertTrue(os.path.isfile(os.path.join(pkg, "MANIFEST.yaml")))
        spec_path = os.path.join(root, "demo", "input", "demo_handoff.yaml")
        self.assertTrue(os.path.isfile(spec_path))
        with open(spec_path, encoding="utf-8") as fh:
            spec = yaml.safe_load(fh)
        self.assertEqual(spec.get("package"), "handoff/%s" % pkg_id)
        # 导入后 check 通过：plan 级包按推导出的检查停点（gates 含 handoff 的
        # 最低档停点）扫描，全部判据齐备。
        proc2 = _run_cli(root, "package", "demo", "check")
        self.assertEqual(proc2.returncode, 0, proc2.stdout + proc2.stderr)
        self.assertIn("结论：通过", proc2.stdout)

    def test_package_check_stops_derive_from_model(self):
        root = self.copy()
        mod = _cli()
        from framework import flow
        from framework.gates import handoff as hd
        model_stops = sorted(int(s["id"]) for s in flow.load()["stops"]
                             if "handoff" in [str(g) for g in (s.get("gates") or [])])
        # 模型里带 handoff 闸门的停点与闸门三档（STOP_NEEDS 的键）对齐。
        self.assertEqual(model_stops, sorted(hd.STOP_NEEDS))
        # CLI 层按包级别推导检查集；停点号一律来自模型，不在 CLI 写死。
        self.assertEqual(mod._handoff_check_ids("plan"), [1])
        self.assertEqual(mod._handoff_check_ids("rtl"), [1, 12])
        self.assertEqual(mod._handoff_check_ids("signoff"), [1, 12, 15])
        self.assertEqual(mod._handoff_check_ids(""), [1])  # 未知级别按最低档
        for sid in mod._handoff_check_ids("signoff"):
            self.assertIn(sid, flow.stop_ids())

    def test_item_kind_choices_follow_engine(self):
        mod = _cli()
        parser = mod.build_parser()
        # 引擎 ITEM_KINDS 的每个种类都进得了解析（解析层面，不落库）。
        for kind in mod.ITEM_KINDS:
            args = parser.parse_args(["item", "demo", "open", "--kind", kind])
            self.assertEqual(args.kind, kind)
        args = parser.parse_args(["item", "demo", "open", "--kind", "缺陷"])
        self.assertEqual(args.kind, "缺陷")
        # 空串保留（list 等动作不带 --kind）。
        self.assertEqual(parser.parse_args(["item", "demo", "list"]).kind, "")
        # 引擎已删除的旧种类在 argparse 层就被拒。
        with self.assertRaises(SystemExit):
            parser.parse_args(["item", "demo", "open", "--kind", "综合优化"])


if __name__ == "__main__":
    unittest.main()
