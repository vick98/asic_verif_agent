# 作者：vick
# 邮箱：ykun@yk9811.com

"""失败用例回放生成器（case record -> replay）。

读取回归失败时落盘的用例记录 `cases/<case_id>.json`（字段：test/seed/config/versions/
first_error，另可带 regression/constraint_ids/stimulus_digest/repro_cmd 等），生成：
    cases/<case_id>_repro.sv   回放用例骨架（`uvm_component_utils 注册；不做 randomize；
                               读 cases/<case_id>.mem 回放同一配置/输入）
    cases/<case_id>.mem        配置/输入快照占位（KEY=VALUE + TX 逐事务行）

头部标「生成物，请勿手改」与重生成命令；默认不覆盖，--force 时先备份。
只用标准库 + PyYAML，不 import 开发框架代码。

用法（在 asic_verif_agent/ 下执行）：
    python3 tools/gen_replay.py --sys-root . --case CASE-RAND-0137-s4721
    python3 tools/gen_replay.py --sys-root . --all
    python3 tools/gen_replay.py --sys-root . --case CASE-... --dut op_mac1 --force
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import sys

GENERATED_MARK = "生成物，请勿手改"
GENERATOR = "tools/gen_replay.py"
REQUIRED_FIELDS = ("test", "seed", "versions", "config", "first_error")


class ReplayError(Exception):
    """case record 缺失或字段不合法。"""


# ---------------------------------------------------------------- 基础工具


def _today() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d")


def _read_json(path: str):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _sv_ident(name: str) -> str:
    text = re.sub(r"[^0-9A-Za-z_]", "_", str(name or "").strip())
    text = re.sub(r"_+", "_", text).strip("_")
    if not text:
        text = "n"
    if text[0].isdigit():
        text = "n_" + text
    return text


def _flat(value, prefix=""):
    """把 dict 压平成 [(key, value)]；列表按索引展开。"""
    out = []
    if isinstance(value, dict):
        for key in value:
            out.extend(_flat(value[key], "%s.%s" % (prefix, key) if prefix else str(key)))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            out.extend(_flat(item, "%s[%d]" % (prefix, index)))
    else:
        out.append((prefix, value))
    return out


def _escape(value) -> str:
    """mem 行内值：去换行、去行首特殊符。"""
    text = str(value).replace("\r", " ").replace("\n", " ")
    return text.strip()


def _first_error(record) -> dict:
    value = record.get("first_error")
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        return {"message": value}
    return {}


def _derive_dut(record: dict, sys_name: str, override: str) -> str:
    if override:
        return _sv_ident(override)
    test = str(record.get("test") or "")
    matched = re.match(r"^([A-Za-z_]\w*?)_tc_", test)
    if matched:
        return _sv_ident(matched.group(1))
    return _sv_ident(sys_name)


# ---------------------------------------------------------------- 用例记录


def load_record(case_path: str) -> dict:
    try:
        record = _read_json(case_path)
    except ValueError as exc:
        raise ReplayError("case record 解析失败（%s）：%s" % (case_path, exc))
    if not isinstance(record, dict):
        raise ReplayError("case record 必须是 JSON 对象（%s）" % case_path)
    missing = [key for key in REQUIRED_FIELDS if not record.get(key)]
    if missing:
        raise ReplayError("case record 缺字段：%s（%s）" % ("、".join(missing), case_path))
    return record


def _case_paths(sys_root: str, case_id: str):
    cases_dir = os.path.join(sys_root, "cases")
    record = os.path.join(cases_dir, "%s.json" % case_id)
    repro = os.path.join(cases_dir, "%s_repro.sv" % case_id)
    mem = os.path.join(cases_dir, "%s.mem" % case_id)
    return record, repro, mem


# ---------------------------------------------------------------- 内容生成


def _file_header(case_id: str, sys_root_hint: str) -> str:
    return "\n".join([
        "/*========================================FILE_HEADER=====================================",
        "# Filename: cases/%s_repro.sv" % case_id,
        "# 维护角色: v_regress（生成物，回放用例；修复后作为防回归用例保留）",
        "# 是否可综合：否",
        "# %s（本文件由 %s 生成）" % (GENERATED_MARK, GENERATOR),
        "# 重生成命令（在 asic_verif_agent/ 下执行）：",
        "#   python3 tools/gen_replay.py --sys-root <sys_root> --case %s --force" % case_id,
        "#-----------------------------------------------------------------------------------------",
        "# Description:",
        "        失败用例回放骨架：固定同一 seed/配置，按 cases/%s.mem 回放输入（不做 randomize）。" % case_id,
        "# 规格引用: regress_doc/<sys>_regress_plan.md §失败分诊与用例记录",
        "#-----------------------------------------------------------------------------------------",
        "# 变更记录: %s 由 %s 生成" % (_today(), GENERATOR),
        "=========================================FILE_HEADER====================================*/",
        "",
    ])


def build_repro_sv(case_id: str, record: dict, dut: str) -> str:
    guard = "U_%s_REPRO" % _sv_ident(case_id).upper()
    cls = "%s_tc_repro_%s" % (dut, _sv_ident(case_id).lower())
    error = _first_error(record)
    lines = [
        _file_header(case_id, "<sys_root>"),
        "`timescale 1ns/1ps",
        "`ifndef %s" % guard,
        "`define %s" % guard,
        "",
        "`include \"%s_tb_pkg.sv\"" % dut,
        "",
        "import uvm_pkg::*;",
        "import tb_uvm_common_pkg::*;",
        "import %s_tb_pkg::*;" % dut,
        "",
        "// CASE-ID: %s" % case_id,
        "// 来源 test: %s" % record.get("test"),
        "// 来源 seed: %s（运行时用 +SEED=<seed> 注入，不写死在代码里）" % record.get("seed"),
        "// 来源 run: %s" % record.get("run_id", "（记录未给）"),
        "// 首错 checker: %s" % error.get("checker", "（记录未给）"),
        "// 首错 time: %s" % error.get("time", "（记录未给）"),
        "// 首错 expected: %s" % _escape(error.get("expected", "（记录未给）")),
        "// 首错 actual: %s" % _escape(error.get("actual", "（记录未给）")),
        "",
        "// 回放纪律：",
        "//   1) 不做随机化，逐事务读 cases/%s.mem；" % case_id,
        "//   2) 同一 seed/配置/模型版本下必须复现同一 first_error（否则升级为 TB race/环境问题）；",
        "//   3) 回放用例默认不参与覆盖率与门级门槛，只作为防回归用例保留。",
        "",
        "class %s extends %s_tc_base;" % (cls, dut),
        "    `uvm_component_utils(%s)" % cls,
        "",
        "    function new(string name = \"%s\", uvm_component parent = null);" % cls,
        "        super.new(name, parent);",
        "    endfunction",
        "",
        "    virtual function void build_phase(uvm_phase phase);",
        "        super.build_phase(phase);",
        "        // 骨架未填写：在 cfg 上打开回放开关（如在 cfg 中加 m_replay_en/m_replay_file），",
        "        // 并确认 seed 由 +SEED= 注入（m_cfg.m_seed 在 sim_top 里已赋值）。",
        "        // 例：m_dut_cfg.m_replay_en = 1'b1; m_dut_cfg.m_replay_file = \"cases/%s.mem\";" % case_id,
        "    endfunction",
        "",
        "    virtual task run_phase(uvm_phase phase);",
        "        // 骨架未填写：按 cases/%s.mem 的 TX 行逐事务构造 %s_item，" % (case_id, dut),
        "        // start_item/finish_item 回放（不要 randomize）；下方 run_case 只做计数与结果收口。",
        "        run_case(phase, \"%s\", null, null);" % case_id,
        "    endtask",
        "endclass",
        "",
        "`endif //%s" % guard,
        "",
    ]
    return "\n".join(lines)


def build_mem(case_id: str, record: dict) -> str:
    """配置/输入快照占位：KEY=VALUE 元数据 + TX 逐事务行占位。"""
    lines = [
        "// %s.mem —— 回放输入快照（%s，由 %s 生成）" % (case_id, GENERATED_MARK, GENERATOR),
        "// 重生成命令（在 asic_verif_agent/ 下执行）：",
        "//   python3 tools/gen_replay.py --sys-root <sys_root> --case %s --force" % case_id,
        "// 格式：KEY=VALUE 为配置/元数据；TX 行为逐事务激励（cycle + item 字段），待仿真 TRACE_ITEMS 输出补齐。",
        "",
        "CASE_ID=%s" % _escape(case_id),
        "TEST=%s" % _escape(record.get("test")),
        "SEED=%s" % _escape(record.get("seed")),
        "REGRESSION=%s" % _escape(record.get("regression", "")),
    ]
    for key, value in _flat(record.get("config"), "CONFIG"):
        lines.append("%s=%s" % (_escape(key), _escape(value)))
    for key, value in _flat(record.get("versions"), "VERSION"):
        lines.append("%s=%s" % (_escape(key), _escape(value)))
    for key, value in _flat(_first_error(record), "FIRST_ERROR"):
        lines.append("%s=%s" % (_escape(key), _escape(value)))
    for item in record.get("constraint_ids") or []:
        lines.append("CONSTRAINT_ID=%s" % _escape(item))
    if record.get("stimulus_digest"):
        lines.append("STIMULUS_DIGEST=%s" % _escape(record.get("stimulus_digest")))
    if record.get("repro_cmd"):
        lines.append("REPRO_CMD=%s" % _escape(record.get("repro_cmd")))
    lines += [
        "",
        "# TX 行占位：每行一条事务，建议格式（与平台 driver/monitor 的 trace 输出对齐）：",
        "# TX <cycle> <valid> <data...>",
        "# 待补：把失败重跑时的 TRACE_ITEMS 输出粘贴到本文件（或由 runner 自动追加）。",
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------- 写文件 / CLI


def _backup(path: str) -> str:
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    target = "%s.bak-%s" % (path, stamp)
    index = 1
    while os.path.exists(target):
        target = "%s.bak-%s_%d" % (path, stamp, index)
        index += 1
    shutil.copy2(path, target)
    return target


def _write(path: str, text: str, force: bool) -> bool:
    """返回是否写入；已存在且非 force 时跳过。"""
    if os.path.isfile(path) and not force:
        print("跳过（已存在）：%s（要覆盖加 --force，会先备份）" % path)
        return False
    if os.path.isfile(path):
        print("备份 %s -> %s" % (path, os.path.basename(_backup(path))))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    print("写入 %s" % path)
    return True


def generate_one(sys_root: str, case_id: str, dut_override: str = "",
                 force: bool = False) -> bool:
    record_path, repro_path, mem_path = _case_paths(sys_root, case_id)
    if not os.path.isfile(record_path):
        raise ReplayError("找不到 case record：%s" % record_path)
    record = load_record(record_path)
    sys_name = os.path.basename(os.path.abspath(sys_root).rstrip(os.sep))
    dut = _derive_dut(record, sys_name, dut_override)
    _write(repro_path, build_repro_sv(case_id, record, dut), force)
    _write(mem_path, build_mem(case_id, record), force)
    return True


def _case_ids(sys_root: str) -> list:
    cases_dir = os.path.join(sys_root, "cases")
    if not os.path.isdir(cases_dir):
        return []
    ids = []
    for name in sorted(os.listdir(cases_dir)):
        if not name.endswith(".json") or name.endswith("_repro.json"):
            continue
        ids.append(name[:-len(".json")])
    return ids


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="失败用例记录 -> 回放用例骨架（_repro.sv）与输入快照（.mem）")
    parser.add_argument("--sys-root", default=".", help="验证实例根目录（默认当前目录）")
    parser.add_argument("--case", default="", help="用例记录 id（cases/<case_id>.json 的文件名去后缀）")
    parser.add_argument("--all", action="store_true", help="处理 cases/ 下全部 case record")
    parser.add_argument("--dut", default="", help="DUT 名（缺省从 record.test 的 <dut>_tc_ 前缀推断）")
    parser.add_argument("--force", action="store_true", help="覆盖已存在文件（先备份）")
    args = parser.parse_args(argv)
    if not args.case and not args.all:
        parser.error("必须给 --case <case_id> 或 --all")
    failures = 0
    if args.all:
        case_ids = _case_ids(args.sys_root)
        if not case_ids:
            print("错误：%s 下没有 case record（*.json）" % os.path.join(args.sys_root, "cases"),
                  file=sys.stderr)
            return 1
        for case_id in case_ids:
            try:
                generate_one(args.sys_root, case_id, args.dut, args.force)
            except ReplayError as exc:
                print("错误：%s" % exc, file=sys.stderr)
                failures += 1
        if failures:
            print("完成：%d 个 case 失败" % failures, file=sys.stderr)
            return 1
        return 0
    try:
        generate_one(args.sys_root, args.case, args.dut, args.force)
    except ReplayError as exc:
        print("错误：%s" % exc, file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print("错误：生成失败：%s" % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
