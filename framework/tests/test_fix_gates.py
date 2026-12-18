# 作者：vick
# 邮箱：ykun@yk9811.com

"""闸门层审查修复的回归测试：假通过通道（缺运行记录 hint）、裁决号校验、
trace 空闸门、交付包完整性（HD2/HD7/realpath）与剖面阈值。"""

import hashlib
import os
import unittest

import yaml

from framework.tests.util import RepoTest, make_handoff, write


def blocking(findings):
    """level != hint 的发现（与引擎的阻断口径一致）。"""
    return [item for item in findings if not isinstance(item, dict)
            or item.get("level") != "hint"]


class FixGatesTest(RepoTest):
    def _base(self):
        root = self.copy()
        from framework.state import init_sys
        init_sys(root, "demo")
        return root, os.path.join(root, "demo")

    def _pkg_dir(self, root):
        return os.path.join(root, "demo", "input", "handoff", "H-demo-20260101-01")

    # ① 停点 12：没有 smoke 运行记录时，smoke/sim 闸门必须有阻断发现（不能只是 hint）。
    def test_stop12_missing_smoke_run_blocks(self):
        root, base = self._base()
        write(os.path.join(base, "evidence", "demo_smoke_report.md"),
              "# demo 冒烟报告\n\n## 2. 冒烟子集\n\n- CASE-DEMO-001\n")
        # sim 闸门按语义字段取证据模式（方案 §11.1：不按停点号分支）。
        stop = {"id": 12, "sim_mode": "basic_smoke"}
        state = {"runs": []}
        from framework.gates import sim, smoke
        for findings in (smoke.scan(root, "demo", stop, state, base),
                         sim.scan(root, "demo", stop, state, base)):
            hit = [item for item in blocking(findings) if item.get("rule") == "SM1"]
            self.assertTrue(hit, findings)
            self.assertIn("运行记录", hit[0]["detail"])

    # ② MANIFEST item 缺 sha256 字段 → HD2（不再静默跳过）。
    def test_handoff_item_missing_sha256_is_hd2(self):
        root, base = self._base()
        make_handoff(root, "demo", "plan")
        manifest_path = os.path.join(self._pkg_dir(root), "MANIFEST.yaml")
        with open(manifest_path, encoding="utf-8") as fh:
            manifest = yaml.safe_load(fh)
        manifest["items"][0].pop("sha256")
        write(manifest_path, yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False))
        from framework.gates import handoff
        findings = handoff.scan(root, "demo", {"id": 1}, {}, base)
        hit = [item for item in findings if item.get("rule") == "HD2"
               and "缺 sha256" in item.get("detail", "")]
        self.assertTrue(hit, findings)

    # ③ 包内 CHECKSUMS.sha256：一致时通过；篡改后 → HD7。
    def test_checksums_tamper_is_hd7(self):
        root, base = self._base()
        pkg = self._pkg_dir(root)
        make_handoff(root, "demo", "plan")
        with open(os.path.join(pkg, "MANIFEST.yaml"), encoding="utf-8") as fh:
            manifest = yaml.safe_load(fh)
        lines = []
        for item in manifest["items"]:
            with open(os.path.join(pkg, item["path"]), "rb") as fh:
                digest = hashlib.sha256(fh.read()).hexdigest()
            lines.append("%s  %s" % (digest, item["path"]))
        sums = os.path.join(pkg, "CHECKSUMS.sha256")
        write(sums, "\n".join(lines) + "\n")
        from framework.gates import handoff

        def hd7():
            findings = handoff.scan(root, "demo", {"id": 1}, {}, base)
            return [item for item in findings if item.get("rule") == "HD7"]

        self.assertEqual(hd7(), [])
        tampered = list(lines)
        tampered[0] = ("0" * 64) + tampered[0][64:]
        write(sums, "\n".join(tampered) + "\n")
        self.assertTrue(hd7(), "篡改后的 CHECKSUMS 必须记 HD7")

    # ④ refm_mode=none：契约含 "DUT" 但无真实裁决号 → 违例；引用有效 D 号 → 通过；
    #    引用已撤回 D 号 → 违例。
    def test_refm_none_requires_live_decision_id(self):
        root, base = self._base()
        write(os.path.join(base, "testbench", "demo_dut", "demo_dut_tb_pkg.sv"), "")
        write(os.path.join(base, "env_doc", "demo_dut_refm_spec.md"),
              "# 参考模型规格\n\n## 2. 比对\n\n输出比对。\n")
        write(os.path.join(base, "env_doc", "demo_dut_scb_spec.md"),
              "# scoreboard 规格\n\n## 2. 条件\n\n输出、断言、超时。\n")
        contract = os.path.join(base, "env_doc", "demo_refm_contract.md")
        from framework.gates import refm

        def vg2():
            findings = refm.scan(root, "demo", {"id": 7}, self._state, base)
            return [item for item in findings if item.get("rule") == "VG2"]

        live = {"id": "D2-001", "kind": "方向", "content": "C 模型接入方式：仅对账",
                "stop": 7, "source": "I001/接受", "time": "2026-01-01 00:00:00"}
        withdrawn = dict(live, id="D2-002", withdrawn=True)

        self._state = {"decisions": {"2": [live]}}
        write(contract, "refm_mode: none\nDUT 接入由 scoreboard 承担。\n")
        self.assertTrue(any("裁决号" in item["detail"] for item in vg2()),
                        "含 DUT 不等于引用裁决号")

        write(contract, "refm_mode: none\nDUT 接入方式接受裁决：D2-001。\n")
        self.assertEqual(vg2(), [])

        self._state = {"decisions": {"2": [withdrawn]}}
        self.assertTrue(any("裁决号" in item["detail"] for item in vg2()),
                        "已撤回的裁决号不构成引用")

    # ⑤ GLS 失败豁免：正文引用已撤回/记录类裁决 → 违例；引用有效的方向类裁决 → 通过。
    def test_gls_failure_requires_directional_decision(self):
        root, base = self._base()
        write(os.path.join(base, "evidence", "demo_gls_report.md"),
              "# GLS 报告\n\n时序违例已由 D5-001 豁免；X 汇总见附录；scan/DFT 旁路已登记。\n")
        state = {"runs": [{"capability": "sim", "status": "fail",
                           "scope": {"scenario": "gls", "netlist": "netlist/x.v",
                                     "sdf": "netlist/x.sdf"},
                           "checks": {}}]}
        from framework.gates import gatelevel

        def gls3():
            findings = gatelevel.scan(root, "demo", {"id": 15}, state, base)
            return [item for item in findings if item.get("rule") == "GLS3"]

        row = lambda did, kind, withdrawn=False: {  # noqa: E731
            "id": did, "kind": kind, "content": "网表时序违例豁免",
            "stop": 15, "source": "I001/豁免", "time": "2026-01-01 00:00:00",
            "withdrawn": withdrawn}

        state["decisions"] = {"5": [row("D5-001", "方向", withdrawn=True)]}
        self.assertTrue(gls3(), "已撤回裁决不能豁免 GLS 失败")

        state["decisions"] = {"5": [row("D5-001", "记录")]}
        self.assertTrue(gls3(), "记录类裁决不能豁免 GLS 失败")

        state["decisions"] = {"5": [row("D5-001", "数值")]}
        self.assertEqual(gls3(), [])

    # ⑥ 矩阵缺失 → trace 闸门（run.py 注册表里的真实现）记 TR2 违例；表齐后通过。
    def test_trace_gate_checks_matrix(self):
        root, base = self._base()
        stop = {"id": 3, "inputs": ["vplan_doc/{sys}_trace_matrix.md"]}
        from framework.gates import run as gate_run
        self.assertIsNotNone(getattr(gate_run.GATES["trace"], "__call__", None))

        findings = gate_run.GATES["trace"](root, "demo", stop, {}, base)
        self.assertTrue(any(item.get("rule") == "TR2" and "缺少追溯矩阵" in item.get("detail", "")
                            for item in findings), findings)

        matrix = ("# demo 功能点追溯矩阵\n\n"
                  "## 2. 统计口径\n\n行 = 功能点。\n\n"
                  "## 3. 追溯矩阵\n\n"
                  "| 功能点 | 来源 | 用例 | 覆盖 bin | 最近结果 | 状态 | 断点 |\n"
                  "|---|---|---|---|---|---|---|\n"
                  "| VP-DEMO-001 | A001 | CASE-DEMO-001 | cg_demo.basic | 待回归 | 闭合 | — |\n"
                  "| VP-DEMO-002 | A001 |  | cg_demo.reset | 待回归 | 缺口 |  |\n")
        write(os.path.join(base, "vplan_doc", "demo_trace_matrix.md"), matrix)
        findings = gate_run.GATES["trace"](root, "demo", stop, {}, base)
        details = "；".join(item.get("detail", "") for item in findings)
        self.assertIn("VP-DEMO-002", details, "用例列为空必须记 TR2")
        self.assertIn("断点", details, "缺口无断点说明必须记 TR2")

        fixed = matrix.replace("| VP-DEMO-002 | A001 |  | cg_demo.reset | 待回归 | 缺口 |  |",
                               "| VP-DEMO-002 | A001 | CASE-DEMO-002 | cg_demo.reset | 待回归 | 闭合 | — |")
        write(os.path.join(base, "vplan_doc", "demo_trace_matrix.md"), fixed)
        self.assertEqual(gate_run.GATES["trace"](root, "demo", stop, {}, base), [])

    # ⑦（补充）item 路径中段 ..：realpath 越出包目录必须记 HD5。
    def test_handoff_item_midpath_dotdot_is_hd5(self):
        root, base = self._base()
        pkg = self._pkg_dir(root)
        make_handoff(root, "demo", "plan")
        secret = os.path.join(root, "demo", "secret.md")
        write(secret, "# 包外文件\n")
        manifest_path = os.path.join(pkg, "MANIFEST.yaml")
        with open(manifest_path, encoding="utf-8") as fh:
            manifest = yaml.safe_load(fh)
        with open(secret, "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()
        manifest["items"].append({"kind": "spec", "path": "docs/../../secret.md",
                                  "sha256": digest, "size": 0})
        write(manifest_path, yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False))
        from framework.gates import handoff
        findings = handoff.scan(root, "demo", {"id": 1}, {}, base)
        self.assertTrue(any(item.get("rule") == "HD5" and "越出包目录" in item.get("detail", "")
                            for item in findings), findings)

    # ⑧（补充）{sys}_verif_signoff.md 进入 docs 产物清单（products.py 死分支修复）。
    def test_signoff_doc_enters_docs_products(self):
        root, base = self._base()
        from framework.gates.products import doc_paths
        rel = "signoff/demo_verif_signoff.md"
        self.assertNotIn(rel, doc_paths(base))
        write(os.path.join(base, "signoff", "demo_verif_signoff.md"),
              "# demo 验证签核\n\n本文件由引擎渲染。\n\n## 2. 范围\n\n- 内容\n")
        self.assertIn(rel, doc_paths(base))


if __name__ == "__main__":
    unittest.main()
