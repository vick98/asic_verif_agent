# 作者：vick
# 邮箱：ykun@yk9811.com

"""用例目录（case catalog）：层级与激励分离的机器源。

verification-flow-rework（方案 §7）的事实源分两层：
- `vplan_doc/{sys}_case_catalog_base.yaml`：基础用例目录，V3 冻结基线；
- `vplan_doc/{sys}_case_plan.md`：用例规划表（CASE-ID 行 + 层级列）。

读取顺序：目录 YAML 优先（层级以 tier 列为准），case_plan 表兜底（层级列缺省视为
basic——迁移期文档不因缺列而整体阻断）；两处的 CASE-ID 取并集。基础集（basic）是
V3/V10/V12 的强制范围；advanced/enhanced/directed 属迭代 backlog，不阻断基线停点。
"""

import os

import yaml

from framework.gates.common import cell, column, read_rel, table_by_header

TIERS = ("basic", "advanced", "enhanced", "directed")
DEFAULT_TIER = "basic"


def catalog_path(name):
    return "vplan_doc/%s_case_catalog_base.yaml" % name


def _plan_path(name):
    return "vplan_doc/%s_case_plan.md" % name


def load_catalog(base, name):
    """读用例目录 YAML；返回 {CASE-ID: {"tier": …, "source": "catalog"}}。

    支持两种形状：`cases:` 键下的条目列表，或顶层列表。条目按 CASE-ID 列识别
    （case / case_id / CASE-ID）；无 tier 的条目按 basic 计。
    缺文件、坏 YAML 都返回空表（由闸门另行报缺目录，这里只做读取）。
    """
    path = os.path.join(base, catalog_path(name))
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return {}
    if isinstance(data, dict):
        data = data.get("cases") or []
    out = {}
    if isinstance(data, list):
        for item in data:
            if not isinstance(item, dict):
                continue
            cid = ""
            for key in ("case", "case_id", "CASE-ID", "id"):
                if str(item.get(key) or "").strip():
                    cid = str(item[key]).strip()
                    break
            if not cid:
                continue
            tier = str(item.get("tier") or DEFAULT_TIER).strip().lower()
            out[cid] = {"tier": tier if tier in TIERS else DEFAULT_TIER,
                        "source": "catalog"}
    return out


def load_cases(base, name):
    """全部已登记用例的层级视图：目录 YAML 与 case_plan 表取并集（目录优先）。

    case_plan 表按 层级 列取值，行未给层级按 basic 计（迁移期回退口径，见模块
    docstring）；没有 层级 列时全部行按 basic 计。
    """
    cases = load_catalog(base, name)
    text = read_rel(base, _plan_path(name))
    headers, rows = table_by_header(text, "CASE-ID")
    if headers:
        idx_id = column(headers, "CASE-ID")
        idx_tier = column(headers, "层级", "tier")
        for row in rows:
            cid = cell(row, idx_id)
            if not cid:
                continue
            tier = cell(row, idx_tier).strip().lower() if idx_tier >= 0 else ""
            if cid not in cases:
                cases[cid] = {
                    "tier": tier if tier in TIERS else DEFAULT_TIER,
                    "source": "case_plan"}
    return cases


def basic_case_ids(base, name):
    """基础用例集（层级 basic 的 CASE-ID 集合）——V3/V10/V12 的强制范围。"""
    return {cid for cid, item in load_cases(base, name).items()
            if item.get("tier") == "basic"}


def backlog_case_ids(base, name):
    """非基础（advanced/enhanced/directed）用例集合——迭代 backlog，不阻断基线。"""
    return {cid for cid, item in load_cases(base, name).items()
            if item.get("tier") != "basic"}
