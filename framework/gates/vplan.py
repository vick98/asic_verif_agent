# 作者：vick
# 邮箱：ykun@yk9811.com

"""验证计划闸门：功能点、用例规划与追溯（VP1–VP5、VC1–VC7、TR2）。"""

import json
import os
import re

from framework.gates.common import (
    cell, column, finding, read_rel, table_by_header,
)
from framework.gates.handoff import load_handoff

VP_ID = re.compile(r"^VP-[A-Za-z0-9_]+-\d{3}$")
CASE_ID = re.compile(r"^CASE-[A-Za-z0-9_]+-\d{3}(-\d+)?$")
KINDS = ("directed", "random", "c_model_compare", "sva_only", "replay")
CRITERIA = ("scb", "sva", "golden", "c_model")

# VC6：高风险功能点必须齐 happy + 边界/异常 + 压力/长随机 三视角；压力/长随机
# 视角写在用例计划的“场景”列（类型用 random=长随机 或 directed=压力）。
STRESS_VIEW = re.compile(r"压力|stress|长随机|long[\s_-]?random|长时间|longrun", re.IGNORECASE)
RISK_HIGH = re.compile(r"^高")

# VC7（W9）：交付包寄存器表非空时，用例计划必须有 CSR 标准族用例行——
# “有寄存器表 → 必有 CSR 标准族用例 → 必进回归”闭环的闸门口径（uvmdvgen #15）。
# 保守双条件（一行同时满足才算）：① 场景/类型列命中 csr 或“寄存器标准族”；
# ② 行内含公共层标准序列类名之一（hw_reset/rw/bit_bash/aliasing；virtual 基类
# uvm_tb_csr_base_seq 不算）。寄存器表为空或未导入交付包时不判（防虚假退回）。
CSR_MARK = re.compile(r"csr|寄存器标准族", re.IGNORECASE)
CSR_SEQ_NAME = re.compile(
    r"uvm_tb_csr_(?:hw_reset|rw|bit_bash|aliasing)_seq", re.IGNORECASE)

# VP5：规格一致性 diff 只核对“像端口/寄存器名”的引用——反引号代码段里 ≥4 字符
# 的标识符；框架词汇（类型/判据/产物名）与模块/DUT 名不参与判定。
SPEC_TOKEN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
VP5_ALLOW = frozenset(KINDS + CRITERIA + (
    "vplan_doc", "case_plan", "trace_matrix", "env_arch", "cov_map",
    "tc_list", "sim_top", "golden", "ral", "seed", "seeds", "regmodel",
    "uvm_env", "check",
))


def _vplan_path(name):
    return "vplan_doc/%s_vplan.md" % name


def _case_plan_path(name):
    return "vplan_doc/%s_case_plan.md" % name


def _trace_matrix_rel(stop, name):
    """追溯矩阵路径：优先取停点 inputs 字段声明的路径（{sys} 替换为子系统名），
    没有声明时退回固定产物名（与 chapters.yaml 的 columns: 追溯矩阵 同名表）。"""
    for item in stop.get("inputs") or []:
        rel = str(item).replace("{sys}", name)
        if rel.endswith("_trace_matrix.md"):
            return rel
    return "vplan_doc/%s_trace_matrix.md" % name


def _trace_table(base, rel):
    """读追溯矩阵，返回 (text, headers, rows)；表头按 功能点/状态 列识别。"""
    text = read_rel(base, rel)
    if not text:
        return "", [], []
    headers, rows = table_by_header(text, "功能点", "状态")
    return text, headers, rows


def scan(root, name, stop, state, base):
    sid = int(stop["id"])
    if sid == 1:
        return _scan_vplan(base, name)
    if sid == 3:
        return _scan_case_plan(base, name)
    return []


def scan_trace(root, name, stop, state, base):
    """追溯闸门（TR2）：矩阵存在、表非空、每个功能点的用例列非空、缺口有断点。"""
    rel = _trace_matrix_rel(stop, name)
    text, headers, rows = _trace_table(base, rel)
    findings = []
    if not text:
        return [finding("TR2", rel, "缺少追溯矩阵 %s" % rel)]
    if not headers:
        return [finding("TR2", rel, "追溯矩阵表头缺“功能点/状态”列")]
    if not rows:
        findings.append(finding("TR2", rel, "追溯矩阵没有任何数据行"))
    idx_vp = column(headers, "功能点")
    idx_case = column(headers, "用例", "测试要点")
    idx_status = column(headers, "状态")
    idx_break = column(headers, "断点")
    for row in rows:
        vp = cell(row, idx_vp)
        if not vp:
            continue
        if not cell(row, idx_case):
            findings.append(finding("TR2", rel, "功能点 %s 的用例/测试要点列为空：追溯断链" % vp))
        status = cell(row, idx_status)
        if "缺口" in status and not cell(row, idx_break):
            findings.append(finding("TR2", rel, "追溯状态为缺口但未写断点说明：%s" % vp))
    return findings


def _json_names(pkg_dir, rel):
    """读 extracts JSON 里的名字集合（兼容 list 与 {ports/registers:[…]}）。

    返回 (顶层名字集合, 全部名字集合)；寄存器字段名只进“全部”——
    供 VP5 方向 A（引用必须存在）豁免字段引用，方向 B（漏引）只看顶层名。
    """
    if not pkg_dir:
        return set(), set()
    path = os.path.join(pkg_dir, rel)
    if not os.path.isfile(path):
        return set(), set()
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return set(), set()
    if isinstance(data, dict):
        for key in ("ports", "registers"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
    if not isinstance(data, list):
        return set(), set()
    top = set()
    all_names = set()
    for item in data:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if name:
            top.add(name)
            all_names.add(name)
        for field in item.get("fields") or []:
            if isinstance(field, dict) and field.get("name"):
                all_names.add(str(field["name"]).strip())
    return top, all_names


def _candidate_refs(text):
    """反引号代码段里像端口/寄存器名的引用（≥4 字符标识符；带 ./ / 的路径、bin 排除）。"""
    out = set()
    for span in re.findall(r"`([^`\n]+)`", text or ""):
        for token in re.split(r"[\s,，;；、()（）\[\]{}]+", span):
            token = token.strip("`'\"")
            if len(token) >= 4 and SPEC_TOKEN.match(token):
                out.add(token)
    return out


def _word_in(text, name):
    return bool(re.search(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(name), text or ""))


def _has_csr_family_row(headers, rows) -> bool:
    """用例计划里是否存在 CSR 标准族用例行（VC7 判据，保守双条件）。

    ① 场景/类型列命中 csr 或“寄存器标准族”；② 整行含标准序列类名之一。
    只扫数据行——正文/豁免小节里的 csr 字样不算（防豁免词与散文误豁免）。
    """
    idx_scene = column(headers, "场景")
    idx_kind = column(headers, "类型")
    for row in rows:
        mark_text = "%s %s" % (cell(row, idx_scene), cell(row, idx_kind))
        if not CSR_MARK.search(mark_text):
            continue
        if CSR_SEQ_NAME.search(" ".join(str(c) for c in row)):
            return True
    return False


def _csr_check(base, rel, findings, headers, rows):
    """VC7：交付包寄存器表非空 → 用例计划必须有 CSR 标准族用例行。

    寄存器表为空（如示例实例的“无寄存器”登记）或交付包未导入时不判。
    """
    _manifest, pkg_dir, _hd = load_handoff(base)
    if not pkg_dir:
        return
    regs, _reg_all = _json_names(pkg_dir, "extracts/registers.json")
    if not regs:
        return
    if _has_csr_family_row(headers, rows):
        return
    findings.append(finding("VC7", rel,
        "交付包寄存器表非空（%d 个寄存器）但用例计划缺 CSR 标准族用例行："
        "场景/类型列需含 csr（或类型=寄存器标准族）且行内含标准序列类名之一"
        "（uvm_tb_csr_hw_reset_seq/uvm_tb_csr_rw_seq/uvm_tb_csr_bit_bash_seq/"
        "uvm_tb_csr_aliasing_seq，可用 gen_ral --emit-csr-tests 产出骨架）；豁免需 D 号"
        % len(regs)))


# 生成物头部（G1 要求的标记与重生成命令行）。头部里的反引号词是框架词汇
# （TraceMatrix、命令行等），不是端口/寄存器引用，VP5 扫描前剔除，
# 避免"G1 要求带标记、VP5 又把标记当违例"的自相矛盾。
_GEN_HEADER_LINE = re.compile(r"^>.*(?:生成物，请勿手改|重生成：).*$", re.M)


def _strip_gen_header(text):
    return _GEN_HEADER_LINE.sub("", text or "")


def _scan_spec_refs(base, name, texts, rel, points):
    """VP5：交付包 extracts（ports.json/registers.json）与验证计划/追溯矩阵引用的
    端口/寄存器名做一致性比对：引用交付包不存在的名字（拼写/改名不同步）、
    或漏引交付包已有名字（换包新增未回推规划），都记违例。
    交付包未导入（HD0/HD1 自己会报）或 extracts 为空时跳过。"""
    manifest, pkg_dir, _hd = load_handoff(base)
    if not pkg_dir:
        return []
    ports, _port_all = _json_names(pkg_dir, "extracts/ports.json")
    regs, reg_all = _json_names(pkg_dir, "extracts/registers.json")
    if not ports and not regs:
        return []
    allow = set(VP5_ALLOW)
    for point in points:
        for token in re.split(r"[\s、,，;；/]+", point.get("module", "")):
            if token:
                allow.add(token)
    source = (manifest or {}).get("source") or {}
    for key in ("dut", "sys", "top"):
        value = str((manifest or {}).get(key) or source.get(key) or "").strip()
        if value:
            allow.add(value)
    refs = set()
    for text in texts:
        refs |= _candidate_refs(_strip_gen_header(text))
    whole = "\n".join(_strip_gen_header(t) for t in texts)
    findings = []
    unknown = sorted(refs - ports - reg_all - allow)
    if unknown:
        findings.append(finding("VP5", rel,
            "引用了交付包 extracts 中不存在的端口/寄存器名：%s（核对 ports.json/registers.json 或改正拼写）"
            % "、".join(unknown[:8])))
    for kind, names in (("端口", ports), ("寄存器", regs)):
        if not names:
            continue
        missing = sorted(n for n in names if not _word_in(whole, n))
        if not missing:
            continue
        if len(missing) < len(names):
            findings.append(finding("VP5", rel,
                "交付包 %s名未在验证计划/追溯矩阵引用（漏引）：%s" % (kind, "、".join(missing[:8]))))
        else:
            findings.append(finding("VP5", rel,
                "交付包 %d 个%s名均未在验证计划/追溯矩阵引用：%s；若本计划确不涉及，请在范围章说明"
                % (len(names), kind, "、".join(sorted(names)[:8])), level="hint"))
    return findings


def _function_points(text):
    headers, rows = table_by_header(text, "VP-ID", "功能点")
    if not headers:
        return [], []
    idx = {
        "id": column(headers, "VP-ID"),
        "text": column(headers, "功能点"),
        "source": column(headers, "来源"),
        "module": column(headers, "模块"),
        "risk": column(headers, "风险"),
        "engine": column(headers, "验证引擎"),
        "criteria": column(headers, "通过准则"),
        "bin": column(headers, "覆盖 bin", "覆盖"),
    }
    points = []
    for row in rows:
        if not any(cell(row, i) for i in idx.values() if i >= 0):
            continue
        points.append({key: cell(row, index) for key, index in idx.items()})
    return points, rows


def _scan_vplan(base, name):
    rel = _vplan_path(name)
    text = read_rel(base, rel)
    findings = []
    if not text:
        return [finding("VP0", rel, "缺少验证计划 %s" % rel)]
    points, _rows = _function_points(text)
    if not points:
        findings.append(finding("VP1", rel, "功能点清单表缺失或表头不是 VP-ID/功能点/…"))
    seen = set()
    for point in points:
        pid = point.get("id", "")
        if not VP_ID.match(pid):
            findings.append(finding("VP1", rel, "功能点编号格式不对：%r（应为 VP-<MOD>-NNN）" % pid))
        if pid in seen:
            findings.append(finding("VP1", rel, "功能点编号重复：%s" % pid))
        seen.add(pid)
        if not point.get("source"):
            findings.append(finding("VP1", rel, "功能点 %s 缺来源" % pid))
        if not point.get("engine"):
            findings.append(finding("VP3", rel, "功能点 %s 缺验证引擎/通过准则" % pid))
        if not any(word in point.get("criteria", "").lower() for word in ENGINE_KEYS):
            findings.append(finding("VP3", rel, "功能点 %s 的通过准则未落到 scb/sva/golden/c_model：%s"
                                    % (pid, point.get("criteria", "") or "（空）")))
    if "范围外" not in text and "不验证" not in text:
        findings.append(finding("VP4", rel, "缺“验证范围与不验证范围”的显式范围外说明"))
    findings.extend(_scan_spec_refs(base, name, [text], rel, points))
    return findings


ENGINE_KEYS = ("scb", "sva", "golden", "c_model", "c-model", "scoreboard", "断言")


def _scan_case_plan(base, name):
    rel = _case_plan_path(name)
    text = read_rel(base, rel)
    findings = []
    if not text:
        return [finding("VC0", rel, "缺少用例规划 %s" % rel)]
    # 功能点清单从 vplan 取
    vp_text = read_rel(base, _vplan_path(name))
    vps, _ = _function_points(vp_text)
    vp_ids = {point["id"] for point in vps if point.get("id")}
    high_risk = {point["id"] for point in vps if RISK_HIGH.match(point.get("risk", ""))}
    headers, rows = table_by_header(text, "CASE-ID", "功能点")
    if not headers:
        return [finding("VC2", rel, "用例规划表缺失或表头不是 CASE-ID/功能点/…"),
                finding("VC1", rel, "无法核对“每个功能点至少一条用例”")]
    idx = {
        "id": column(headers, "CASE-ID"),
        "vp": column(headers, "功能点"),
        "scene": column(headers, "场景"),
        "kind": column(headers, "类型"),
        "config": column(headers, "配置"),
        "rand": column(headers, "约束 ID", "约束"),
        "criteria": column(headers, "判据", "通过准则"),
        "bin": column(headers, "覆盖 bin", "覆盖"),
        "seed": column(headers, "种子"),
        "status": column(headers, "状态"),
    }
    seen = set()
    covered = set()
    stressed = set()
    for row in rows:
        cid = cell(row, idx["id"])
        if not cid:
            continue
        if not CASE_ID.match(cid):
            findings.append(finding("VC2", rel, "CASE-ID 格式不对：%r（应为 CASE-<MOD>-NNN）" % cid))
        if cid in seen:
            findings.append(finding("VC2", rel, "CASE-ID 重复：%s" % cid))
        seen.add(cid)
        vp = cell(row, idx["vp"])
        vp_parts = [item.strip() for item in re.split(r"[\s、,，;；/]+", vp) if item.strip()]
        covered.update(vp_parts)
        view_text = "、".join((cell(row, idx["scene"]), cell(row, idx["kind"]),
                              cell(row, idx["config"]), cell(row, idx["seed"])))
        for pid in vp_parts:
            if pid in high_risk and STRESS_VIEW.search(view_text):
                stressed.add(pid)
        kind = cell(row, idx["kind"]).lower()
        if kind and kind not in KINDS:
            findings.append(finding("VC4", rel, "用例 %s 类型非法：%s" % (cid, kind)))
        if kind == "random" and not cell(row, idx["rand"]):
            findings.append(finding("VC3", rel, "随机用例 %s 缺约束 ID" % cid))
        criteria = cell(row, idx["criteria"]).lower()
        if criteria and not any(word in criteria for word in CRITERIA):
            findings.append(finding("VC4", rel, "用例 %s 判据未落到 scb/sva/golden/c_model：%s"
                                    % (cid, criteria)))
        if not cell(row, idx["seed"]):
            findings.append(finding("VC2", rel, "用例 %s 缺种子策略" % cid))
        if not cell(row, idx["bin"]):
            findings.append(finding("VC2", rel, "用例 %s 缺覆盖 bin" % cid))
    if vp_ids:
        missing = sorted(vp_ids - covered)
        if missing:
            findings.append(finding("VC1", rel, "功能点没有用例行：%s" % "、".join(missing)))
    # VC6：高风险功能点要齐三视角（happy + 边界/异常 + 压力/长随机）
    for pid in sorted(high_risk - stressed):
        findings.append(finding("VC6", rel,
            "高风险功能点 %s 缺“压力/长随机”视角用例（场景列标注 压力/stress/长随机；豁免需 D 号）" % pid))
    # VC7：交付包寄存器表非空 → 必须有 CSR 标准族用例行（W9 闭环）
    _csr_check(base, rel, findings, headers, rows)
    # VP5：vplan + 用例计划 + 追溯矩阵引用的端口/寄存器名 vs 交付包 extracts
    trace_rel = "vplan_doc/%s_trace_matrix.md" % name
    trace_text0 = read_rel(base, trace_rel)
    findings.extend(_scan_spec_refs(base, name, [vp_text, text, trace_text0], rel, vps))
    # TR2：追溯矩阵存在且没有“缺口”未解释
    trace_text, trace_headers, trace_rows = _trace_table(base, trace_rel)
    if not trace_text:
        findings.append(finding("TR2", trace_rel, "缺少追溯矩阵 %s" % trace_rel))
    else:
        if not trace_headers:
            findings.append(finding("TR2", trace_rel, "追溯矩阵表头缺“功能点/状态”列"))
        idx_status = column(trace_headers, "状态")
        idx_break = column(trace_headers, "断点")
        for row in trace_rows:
            status = cell(row, idx_status)
            if "缺口" in status and not cell(row, idx_break):
                findings.append(finding("TR2", trace_rel, "追溯状态为缺口但未写断点说明"))
                break
    return findings
