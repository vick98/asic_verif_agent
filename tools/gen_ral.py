# 作者：vick
# 邮箱：ykun@yk9811.com

"""寄存器模型（RAL）骨架生成器。

输入（按顺序回退）：
    1. 交付包 input/handoff/<pkg>/extracts/registers.json
       （定位方式同 framework/tbgen.py：读 input/<sys>_handoff.yaml 的 package 字段）
    2. env_doc/<sys>_ral_spec.md 的「寄存器表」（寄存器/地址偏移/位域/属性/复位值/说明）

输出（一源多输出）：
    regmodel/<sys>_ral_pkg.sv
      - 每个寄存器一个 uvm_reg 子类（字段 configure + 后门 hdl 路径切片）
      - uvm_reg_block（create_map/add_reg/hdl_path_root/lock_model/覆盖率）
      - uvm_reg_adapter 骨架（reg2bus/bus2reg）
      - uvm_reg_predictor 骨架
    regmodel/<sys>_regs.h
      - C 头文件：<sys>_BASE_ADDR / 寄存器 BYTE_OFFSET / 字段 BIT_WIDTH/
        BIT_OFFSET/BIT_MASK/RESET 宏 + 寄存器结构体（命名参照 rggen-c-header
        的输出风格，供行 7 参考/比对模型同源复用）
    <emit_dir>/<dut>_tc_csr_<kind>_test.sv（--emit-csr-tests <目录> 开，缺省不产出）
      - CSR 标准族用例骨架（W9）：hw_reset/rw/bit_bash/aliasing 每类一个 test
        文件，extends <dut>_tc_base，用公共层 uvm_tb_csr_*_seq + TB_CSR_RUN 宏，
        含排除表装载位（缺省空表=全检查）；文件名/类名按 tbgen 平台命名约定
        （<dut>_tc_<x>_test / extends <dut>_tc_base）。寄存器表为空时不产出。
    头部标「生成物，请勿手改」与重生成命令；校验失败拒绝生成并给出
    「寄存器×字段」级错误；自由文本位域解析时提醒升级为结构化条目。

位域输入两种形态（都接受）：
    1. 自由文本（兼容保留）："en[0] / mode[3:1]:RW:2"（解析时打「建议结构化」提醒）
    2. 结构化字段条目：[{name, msb, lsb, access, reset}]（推荐，生成前强校验）

用法（只用标准库 + PyYAML，不 import 开发框架代码）：
    python3 tools/gen_ral.py --sys-root . --sys timing_sys [--dut op_mac1] [--base-addr 0x0] [--force]
    python3 tools/gen_ral.py --sys-root timing_sys --sys timing_sys --bus-item op_mac1_item
    python3 tools/gen_ral.py --sys-root timing_sys --sys timing_sys \
        --emit-csr-tests testbench/op_add2/tc   # W9：附带产出 CSR 标准族用例骨架
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import sys

import yaml

GENERATED_MARK = "生成物，请勿手改"
GENERATOR = "tools/gen_ral.py"

# UVM access 字符串白名单（configure 的 access 参数按 uvm_reg_field 的约定写）
ACCESS_WORDS = (
    "RW", "RO", "WO", "RC", "RS", "WRC", "WRS", "WC", "WS", "WSRC", "WCRS",
    "W1C", "W1S", "W1T", "W1SRC", "W1CRS", "W0C", "W0S", "W0SRC", "W0CRS",
    "NOACCESS",
)
ACCESS_ALIASES = {
    "rw": "RW", "r/w": "RW", "readwrite": "RW", "读写": "RW", "可读写": "RW",
    "ro": "RO", "readonly": "RO", "只读": "RO", "r": "RO",
    "wo": "WO", "writeonly": "WO", "只写": "WO", "w": "WO",
    "rc": "RC", "rs": "RS", "wrc": "WRC", "wrs": "WRS", "wc": "WC", "ws": "WS",
    "wsrc": "WSRC", "wcrs": "WCRS", "w1c": "W1C", "w1s": "W1S", "w1t": "W1T",
    "w1src": "W1SRC", "w1crs": "W1CRS", "w0c": "W0C", "w0s": "W0S",
    "w0src": "W0SRC", "w0crs": "W0CRS", "noaccess": "NOACCESS",
}
VOLATILE_ACCESS = ("RO", "RC", "RS")


class RalError(Exception):
    """寄存器表缺失或解析失败。"""


# ---------------------------------------------------------------- 基础工具


def _today() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d")


def _read_text(path: str) -> str:
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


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


def _parse_int(value, default=0) -> int:
    """解析 0x1f / 1fh / 'h1f / 'b1010 / 31 / 8'h1f。"""
    text = str(value or "").strip()
    if not text:
        return default
    text = text.replace("_", "")
    if re.fullmatch(r"[01]+b", text, re.I):
        return int(text[:-1], 2)
    matched = re.fullmatch(r"(\d+)'([hdbHDB])([0-9a-fA-F]+)", text)
    if matched:
        base = {"h": 16, "d": 10, "b": 2}[matched.group(2).lower()]
        return int(matched.group(3), base)
    matched = re.fullmatch(r"([0-9a-fA-F]+)[hH]", text)
    if matched:
        return int(matched.group(1), 16)
    matched = re.fullmatch(r"([0-9a-fA-F]+)[bB]", text)
    if matched:
        return int(matched.group(1), 2)
    try:
        return int(text, 0)
    except ValueError:
        return default


def _normalize_access(value, default="RW") -> str:
    text = str(value or "").strip()
    upper = text.upper().replace("_", "").replace(" ", "")
    if upper in ACCESS_WORDS:
        return upper
    low = text.lower().strip()
    if low in ACCESS_ALIASES:
        return ACCESS_ALIASES[low]
    return default


def _strict_access(value):
    """严格 access 解析：不在白名单（含别名）返回 None，由校验器拒绝。"""
    if value is None or str(value).strip() == "":
        return None
    text = str(value).strip()
    upper = text.upper().replace("_", "").replace(" ", "")
    if upper in ACCESS_WORDS:
        return upper
    low = text.lower().strip()
    return ACCESS_ALIASES.get(low)


def _parse_int_strict(value):
    """严格整数解析：失败/为空返回 None（区别于 _parse_int 的静默默认值）。"""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    parsed = _parse_int(text, None)
    return parsed if isinstance(parsed, int) else None


def _parse_offset(value) -> int:
    text = str(value or "").strip()
    if not text:
        return 0
    matched = re.fullmatch(r"(\d+)\s*'[hH]([0-9a-fA-F]+)", text)
    if matched:
        return int(matched.group(2), 16)
    return _parse_int(text)


# ---------------------------------------------------------------- 交付包 / 输入


def _package_candidates(sys_root: str, sys_name: str):
    candidates = []
    decl = os.path.join(sys_root, "input", "%s_handoff.yaml" % sys_name)
    if os.path.isfile(decl):
        try:
            data = yaml.safe_load(_read_text(decl)) or {}
        except yaml.YAMLError as exc:
            raise RalError("交付包导入声明解析失败（%s）：%s" % (decl, exc))
        package = str((data or {}).get("package") or "").strip()
        if package:
            candidates.append(os.path.join(sys_root, package))
            candidates.append(os.path.join(sys_root, "input", package))
            candidates.append(os.path.join(os.path.dirname(decl), package))
    handoff_root = os.path.join(sys_root, "input", "handoff")
    if os.path.isdir(handoff_root):
        for name in sorted(os.listdir(handoff_root)):
            path = os.path.join(handoff_root, name)
            if os.path.isfile(os.path.join(path, "MANIFEST.yaml")):
                candidates.append(path)
    return candidates


def _tables(text: str):
    """解析 Markdown 表：[(headers, rows)]。"""
    out, block = [], []
    for line in text.split("\n"):
        stripped = line.strip()
        if stripped.startswith("|"):
            if re.match(r"^\|[\s\-:|]+\|$", stripped):
                continue
            block.append([cell.strip().strip("`") for cell in stripped.strip("|").split("|")])
        else:
            if block:
                out.append((block[0], block[1:]))
                block = []
    if block:
        out.append((block[0], block[1:]))
    return out


def _column(headers, *names):
    for index, head in enumerate(headers):
        if any(name in head for name in names):
            return index
    return -1


def _cell(row, index):
    return row[index].strip() if 0 <= index < len(row) else ""


def load_registers_from_json(path: str) -> list:
    try:
        data = _read_json(path)
    except ValueError as exc:
        raise RalError("registers.json 解析失败（%s）：%s" % (path, exc))
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        value = data.get("registers")
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
    return []


def load_registers_from_spec(path: str) -> list:
    """从 env_doc/<sys>_ral_spec.md 的寄存器表取行。"""
    text = _read_text(path)
    for headers, rows in _tables(text):
        has_name = _column(headers, "寄存器", "名字") >= 0
        has_offset = _column(headers, "地址偏移", "偏移", "地址") >= 0
        if not (has_name or has_offset):
            continue
        idx = [
            _column(headers, "寄存器", "名字"),
            _column(headers, "地址偏移", "偏移", "地址"),
            _column(headers, "位域", "字段", "bit"),
            _column(headers, "属性", "访问", "access"),
            _column(headers, "复位值", "reset"),
            _column(headers, "说明", "描述"),
        ]
        registers = []
        for row in rows:
            name = _cell(row, idx[0])
            if not name:
                continue
            registers.append({
                "name": name,
                "offset": _cell(row, idx[1]),
                "fields": _cell(row, idx[2]),
                "access": _cell(row, idx[3]),
                "reset": _cell(row, idx[4]),
                "description": _cell(row, idx[5]),
            })
        if registers:
            return registers
    return []


def load_registers(sys_root: str, sys_name: str):
    """按 registers.json -> ral_spec.md 的顺序取寄存器表；返回 (registers, source)。"""
    searched = []
    for path in _package_candidates(sys_root, sys_name):
        json_path = os.path.join(path, "extracts", "registers.json")
        searched.append(json_path)
        if os.path.isfile(json_path):
            registers = load_registers_from_json(json_path)
            if registers:
                return registers, json_path
            break
    spec_path = os.path.join(sys_root, "env_doc", "%s_ral_spec.md" % sys_name)
    searched.append(spec_path)
    if os.path.isfile(spec_path):
        registers = load_registers_from_spec(spec_path)
        if registers:
            return registers, spec_path
    raise RalError(
        "没有解析到寄存器表。已查找：\n  %s\n"
        "处置：① 确认交付包 extracts/registers.json 有寄存器行；"
        "② 或在 env_doc/%s_ral_spec.md 写「寄存器/地址偏移/位域/属性/复位值」表；"
        "③ 表头必须含「寄存器」或「地址偏移」列。" % ("\n  ".join(searched), sys_name)
    )


# ---------------------------------------------------------------- 字段解析


def _split_field_tokens(fields) -> list:
    if isinstance(fields, list):
        return fields
    text = str(fields or "").strip()
    if not text:
        return []
    tokens = [token.strip() for token in re.split(r"[,;，；\n]", text) if token.strip()]
    # 位域列常用 "en[0] / mode[3:1]" 写法：把 "/" 也当分隔符（R/W 这类访问词除外）。
    out = []
    for token in tokens:
        if "/" in token and token.strip().lower() not in ("r/w", "rw", "r/wc"):
            parts = [part.strip() for part in token.split("/") if part.strip()]
            out.extend(parts)
        else:
            out.append(token)
    return out


def _parse_one_field(token, default_access="RW", next_lsb=0, default_reset=0):
    """解析一个字段：支持 'en[0]'、'mode[3:1]:RW:2'、'[7:0] data' 等常见写法。"""
    if isinstance(token, dict):
        name = _sv_ident(token.get("name") or token.get("field") or "")
        bits = token.get("bits") if token.get("bits") is not None else token.get("range")
        msb = token.get("msb")
        lsb = token.get("lsb")
        access = _normalize_access(token.get("access"), default_access)
        reset = _parse_int(token.get("reset"), default_reset)
        if bits is not None:
            parsed = _bits_from_text(str(bits))
            if parsed:
                msb, lsb = parsed
        if not name:
            name = "field%d" % (next_lsb + 1)
        if msb is None or lsb is None:
            msb = lsb = next_lsb
        return {"name": name, "msb": max(int(msb), int(lsb)), "lsb": min(int(msb), int(lsb)),
                "access": access, "reset": reset}

    text = str(token)
    # 1) 先摘出位域范围：范围里的冒号不能留给后面的 reset 解析。
    parsed_bits = _bits_from_text(text)
    if parsed_bits:
        text = re.sub(r"\[\s*\d+\s*(?::\s*\d+\s*)?\]", " ", text)
    # 2) 访问属性
    access = _normalize_access("", default_access)
    matched = re.search(r"\b(" + "|".join(ACCESS_WORDS) + r"|R/W)\b", text, re.I)
    if matched:
        access = _normalize_access(matched.group(1), default_access)
        text = text[:matched.start()] + " " + text[matched.end():]
    # 3) 复位值（剩余文本里只可能是 :/= 后面的数字）
    reset = default_reset
    matched = re.search(
        r"(?:=|:|复位值?|reset)\s*(0x[0-9a-fA-F]+|\d*'[hdbHDB][0-9a-fA-F]+|[0-9a-fA-F]+[hH]|\d+)",
        text)
    if matched:
        reset = _parse_int(matched.group(1), default_reset)
        text = text[:matched.start()] + " " + text[matched.end():]
    name_match = re.search(r"[A-Za-z_]\w*", text)
    name = _sv_ident(name_match.group(0)) if name_match else "field%d" % (next_lsb + 1)
    if parsed_bits:
        msb, lsb = parsed_bits
    else:
        msb = lsb = next_lsb
    return {"name": name, "msb": max(msb, lsb), "lsb": min(msb, lsb),
            "access": access, "reset": reset}


def _bits_from_text(text: str):
    matched = re.search(r"\[\s*(\d+)\s*(?::\s*(\d+)\s*)?\]", text)
    if matched:
        msb = int(matched.group(1))
        lsb = int(matched.group(2)) if matched.group(2) is not None else msb
        return msb, lsb
    matched = re.search(r"(\d+)\s*[:：]\s*(\d+)", text)
    if matched:
        return int(matched.group(1)), int(matched.group(2))
    return None


STRUCTURED_FIELDS_HINT = ("建议结构化：fields 改为字段级条目 "
                          "[{name, msb, lsb, access, reset}]（结构化输入才做生成前强校验）")


def _structured_field(entry, reg_access, reg_reset, reg_label, field_label):
    """结构化字段条目 -> 规范字段 dict；返回 (field, error)，非法时 error 非空。

    reg_label/field_label 用于错误定位（「寄存器 X×字段 Y」）。
    """
    where = "寄存器 %s×字段 %s" % (reg_label, field_label)
    name = str(entry.get("name") or entry.get("field") or "").strip()
    if not name:
        return None, "%s：缺 name" % where
    msb_raw, lsb_raw = entry.get("msb"), entry.get("lsb")
    if msb_raw is None or lsb_raw is None:
        bits = entry.get("bits") if entry.get("bits") is not None else entry.get("range")
        if bits is not None:
            parsed = _bits_from_text(str(bits))
            if parsed:
                msb_raw, lsb_raw = parsed
    if msb_raw is None or lsb_raw is None:
        return None, "%s：缺 msb/lsb（或 bits 范围）" % where
    msb = _parse_int_strict(msb_raw)
    lsb = _parse_int_strict(lsb_raw)
    if msb is None or lsb is None:
        return None, "%s：msb/lsb 不是整数（%r/%r）" % (where, msb_raw, lsb_raw)
    if msb < lsb:
        return None, "%s：msb(%d) < lsb(%d)" % (where, msb, lsb)
    access = reg_access
    if entry.get("access") not in (None, ""):
        access = _strict_access(entry.get("access"))
        if access is None:
            return None, "%s：access %r 不在 UVM access 白名单" % (where, entry.get("access"))
    reset = reg_reset
    if entry.get("reset") is not None:
        reset = _parse_int_strict(entry.get("reset"))
        if reset is None:
            return None, "%s：reset 不是整数（%r）" % (where, entry.get("reset"))
    return {"name": _sv_ident(name), "msb": msb, "lsb": lsb,
            "access": access, "reset": reset}, None


def build_registers(raw_registers, sys_name: str):
    """原始寄存器行 -> 规范化的 {name, offset, width, access, fields[]}。

    fields 支持两种形态：自由文本（_split_field_tokens 正则猜，打「建议结构化」
    提醒）与结构化条目 [{name, msb, lsb, access, reset}]（严格解析）。
    解析失败给出明确错误（哪一行、缺什么）；自由文本字段解析失败时退化为
    整寄存器单字段（wid=寄存器宽度）并返回 warning。结构化条目非法时直接
    记错误（生成前校验器会拒绝生成）。
    """
    registers, errors, warnings = [], [], []
    for index, item in enumerate(raw_registers, 1):
        raw_name = str(item.get("name") or item.get("寄存器") or "").strip()
        if not raw_name:
            errors.append("第 %d 行寄存器缺名字" % index)
            continue
        name = _sv_ident(raw_name)
        offset_text = item.get("offset", item.get("地址偏移", ""))
        if str(offset_text or "").strip() == "":
            errors.append("寄存器 %s 缺地址偏移" % raw_name)
            continue
        offset = _parse_offset(offset_text)
        raw_access = item.get("access")
        if raw_access is None or str(raw_access).strip() == "":
            reg_access = "RW"
        else:
            reg_access = _strict_access(raw_access)
            if reg_access is None:
                errors.append("寄存器 %s：access %r 不在 UVM access 白名单"
                              % (raw_name, raw_access))
                continue
        reg_reset = _parse_int(item.get("reset"), 0)
        raw_fields = item.get("fields", item.get("位域", item.get("字段")))
        structured = (isinstance(raw_fields, list) and bool(raw_fields)
                      and all(isinstance(entry, dict) for entry in raw_fields))
        width_raw = item.get("width", item.get("位宽"))
        width = _parse_int_strict(width_raw) if width_raw not in (None, "") else None
        if width_raw not in (None, "") and width is None:
            errors.append("寄存器 %s：width 不是整数（%r）" % (raw_name, width_raw))
            continue
        fields = []
        if structured:
            field_errors = []
            for field_index, entry in enumerate(raw_fields, 1):
                field_label = str(entry.get("name") or entry.get("field") or "").strip() \
                    or str(field_index)
                field, error = _structured_field(
                    entry, reg_access, reg_reset, raw_name, field_label)
                if error:
                    field_errors.append(error)
                else:
                    fields.append(field)
            if field_errors:
                errors.extend(field_errors)
                continue
            if not fields:
                fields = [{"name": "field0", "msb": 31, "lsb": 0,
                           "access": reg_access, "reset": reg_reset}]
            width = width if width is not None else 32
        else:
            if raw_fields:
                warnings.append("寄存器 %s 的位域为自由文本，%s" % (raw_name, STRUCTURED_FIELDS_HINT))
            tokens = _split_field_tokens(raw_fields) if raw_fields is not None else []
            next_lsb = 0
            used_names = set()
            for token in tokens:
                try:
                    field = _parse_one_field(token, reg_access, next_lsb, reg_reset)
                except Exception as exc:  # 字段行异常不应整体失败
                    warnings.append("寄存器 %s 的字段 %r 解析失败（%s），退化为整寄存器字段"
                                    % (raw_name, token, exc))
                    fields = []
                    break
                if field["name"] in used_names:
                    field["name"] = "%s_%d" % (field["name"], len(fields) + 1)
                used_names.add(field["name"])
                fields.append(field)
                next_lsb = field["msb"] + 1
            if not fields:
                width = 32
                fields = [{"name": "field0", "msb": width - 1, "lsb": 0,
                           "access": reg_access, "reset": reg_reset}]
            width = max(field["msb"] for field in fields) + 1
        registers.append({
            "name": name,
            "raw_name": raw_name,
            "offset": offset,
            "width": width,
            "access": reg_access,
            "description": str(item.get("description") or ""),
            "fields": fields,
        })
    if errors:
        raise RalError("寄存器表解析失败：\n  " + "\n  ".join(errors))
    return registers, warnings


# ---------------------------------------------------------------- 生成前校验器


def validate_registers(registers, base_addr=0, bus_bytes=4) -> list:
    """生成前校验：位域/地址/access/复位值，任一失败返回错误列表（拒绝生成）。

    错误信息定位到「寄存器×字段」。校验通过返回 []。
    """
    errors = []
    seen_offsets = {}
    for reg in registers:
        rname = str(reg.get("raw_name") or reg.get("name") or "?")
        # 1) access 对照 UVM access 白名单
        if reg.get("access") not in ACCESS_WORDS:
            errors.append("寄存器 %s：access %r 不在 UVM access 白名单（%s）"
                          % (rname, reg.get("access"), "/".join(ACCESS_WORDS)))
        # 2) 地址偏移：非负、按总线字对齐、寄存器间不冲突
        offset = int(reg.get("offset", 0))
        if offset < 0:
            errors.append("寄存器 %s：地址偏移 0x%x 为负" % (rname, offset))
        elif offset % bus_bytes:
            errors.append("寄存器 %s：地址偏移 0x%x 未按 %d 字节对齐"
                          % (rname, offset, bus_bytes))
        elif offset in seen_offsets:
            errors.append("寄存器 %s：地址偏移 0x%x 与寄存器 %s 冲突"
                          % (rname, offset, seen_offsets[offset]))
        else:
            seen_offsets[offset] = rname
        # 3) 位域与复位值
        width = int(reg.get("width", 32))
        prev = None
        for field in sorted(reg.get("fields") or [], key=lambda f: f.get("lsb", 0)):
            fname = str(field.get("name") or "?")
            where = "寄存器 %s×字段 %s" % (rname, fname)
            msb, lsb = int(field.get("msb", 0)), int(field.get("lsb", 0))
            size = msb - lsb + 1
            if lsb < 0:
                errors.append("%s：lsb(%d) 为负" % (where, lsb))
            if msb < lsb:
                errors.append("%s：msb(%d) < lsb(%d)" % (where, msb, lsb))
            if msb >= width:
                errors.append("%s：msb(%d) 超出寄存器位宽 %d" % (where, msb, width))
            if prev is not None and lsb <= prev["msb"]:
                errors.append("%s：位域 [%d:%d] 与字段 %s [%d:%d] 重叠"
                              % (where, msb, lsb, prev["name"], prev["msb"], prev["lsb"]))
            prev = field
            reset = int(field.get("reset", 0))
            if reset < 0 or reset >= (1 << size):
                errors.append("%s：复位值 0x%x 超出字段位宽 %d（[%d:%d]）"
                              % (where, reset, size, msb, lsb))
    return errors


# ---------------------------------------------------------------- SV 生成


def _file_header(sys_name: str, sys_root_hint: str, dut: str, bus_item: str = "",
                 base_addr: int = 0) -> str:
    command = ("python3 tools/gen_ral.py --sys-root <sys_root> --sys %s --dut %s"
               " --base-addr 0x%x%s --force"
               % (sys_name, dut, base_addr,
                  " --bus-item %s" % bus_item if bus_item else ""))
    return "\n".join([
        "/*========================================FILE_HEADER=====================================",
        "# Filename: regmodel/%s_ral_pkg.sv" % sys_name,
        "# 维护角色: v_ral（生成物由总工具重生成；业务改动仍需人工确认）",
        "# 是否可综合：否",
        "# %s（本文件由 %s 生成）" % (GENERATED_MARK, GENERATOR),
        "# 重生成命令（在 asic_verif_agent/ 下执行）：",
        "#   %s" % command,
        "#-----------------------------------------------------------------------------------------",
        "# Description:",
        "        %s 寄存器模型骨架：uvm_reg_block / uvm_reg / uvm_reg_field / adapter / predictor。" % sys_name,
        "        地址/位域/属性/复位值来自交付包 extracts/registers.json 或 env_doc/%s_ral_spec.md。" % sys_name,
        "        一源多输出：同一寄存器表同时生成 regmodel/%s_regs.h（C 头文件，C 模型同源复用）。" % sys_name,
        "# 规格引用: env_doc/%s_ral_spec.md §地址映射与寄存器清单" % sys_name,
        "#-----------------------------------------------------------------------------------------",
        "# 变更记录: %s 由 %s 生成" % (_today(), GENERATOR),
        "=========================================FILE_HEADER====================================*/",
        "",
    ])


def build_ral_pkg(sys_name: str, dut: str, registers, bus_item: str = "",
                  base_addr: int = 0) -> str:
    guard = "U_%s_RAL_PKG" % _sv_ident(sys_name).upper()
    lines = [
        _file_header(sys_name, "<sys_root>", dut, bus_item=bus_item, base_addr=base_addr),
        "`timescale 1ns/1ps",
        "`include \"uvm_macros.svh\"",
        "`ifndef %s" % guard,
        "`define %s" % guard,
        "",
        "package %s_ral_pkg;" % _sv_ident(sys_name),
        "    import uvm_pkg::*;",
    ]
    if bus_item:
        lines += [
            "    // 前门 adapter 需要总线事务类型：由 <dut>_tb_pkg 提供（编译顺序：tb_pkg -> reg_pkg）。",
            "    import %s_tb_pkg::*;" % _sv_ident(dut),
        ]
    lines += ["", "    //====== 寄存器类：字段 configure 与后门 hdl 路径切片 ================="]
    for reg in registers:
        lines += [
            "",
            "    //------ %s：偏移 0x%02x，位宽 %d，属性 %s ------" % (
                reg["raw_name"], reg["offset"], reg["width"], reg["access"]),
            "    class %s_reg_%s extends uvm_reg;" % (_sv_ident(sys_name), reg["name"]),
            "        `uvm_object_utils(%s_reg_%s)" % (_sv_ident(sys_name), reg["name"]),
        ]
        for field in reg["fields"]:
            lines.append("        rand uvm_reg_field m_%s;" % field["name"])
        lines += [
            "",
            "        function new(string name = \"%s_reg_%s\");" % (_sv_ident(sys_name), reg["name"]),
            "            super.new(name, %d, UVM_NO_COVERAGE);" % reg["width"],
            "        endfunction",
            "",
            "        virtual function void build();",
        ]
        for field in reg["fields"]:
            size = field["msb"] - field["lsb"] + 1
            volatile = 1 if field["access"] in VOLATILE_ACCESS else 0
            is_rand = 1 if field["access"] in ("RW", "W1C", "W1S", "W1T", "WRC", "WRS") else 0
            lines += [
                "            m_%s = uvm_reg_field::type_id::create(\"m_%s\");" % (
                    field["name"], field["name"]),
                "            m_%s.configure(this, %d, %d, \"%s\", %d, 'h%x, 1, %d, 0);" % (
                    field["name"], size, field["lsb"], field["access"], volatile,
                    field["reset"], is_rand),
                "            // 后门：字段 HDL 路径切片（网表仿真按剖面关闭）",
                "            // add_hdl_path_slice(\"%s_%s\", %d, %d);" % (
                    reg["name"], field["name"], field["lsb"], size),
            ]
        lines += ["        endfunction", "    endclass"]

    lines += [
        "",
        "    //====== 寄存器块：create_map / add_reg / hdl_path_root / lock_model =======",
        "    class %s_reg_block extends uvm_reg_block;" % _sv_ident(sys_name),
        "        `uvm_object_utils(%s_reg_block)" % _sv_ident(sys_name),
        "",
        "        uvm_reg_map m_map;",
    ]
    for reg in registers:
        lines.append("        rand %s_reg_%s m_%s;" % (_sv_ident(sys_name), reg["name"], reg["name"]))
    lines += [
        "",
        "        function new(string name = \"%s_reg_block\");" % _sv_ident(sys_name),
        "            super.new(name, UVM_NO_COVERAGE);",
        "        endfunction",
        "",
        "        virtual function void build();",
        "            // RAL2：后门根路径；网表/门级仿真不需要后门时由剖面关闭（不要手删）。",
        "            add_hdl_path_root(\"%s\", \"RTL\");" % _sv_ident(dut),
        "            m_map = create_map(\"m_map\", 'h0, 4, UVM_LITTLE_ENDIAN, 1);",
        "",
    ]
    for reg in registers:
        lines += [
            "            m_%s = %s_reg_%s::type_id::create(\"m_%s\");" % (
                reg["name"], _sv_ident(sys_name), reg["name"], reg["name"]),
            "            m_%s.configure(this, null, \"\");" % reg["name"],
            "            m_%s.build();" % reg["name"],
            "            m_map.add_reg(m_%s, 'h%x, \"%s\");" % (reg["name"], reg["offset"], reg["access"]),
            "            // add_hdl_path_slice(\"%s\", -1, -1);    // 整寄存器后门切片（可选）" % reg["name"],
            "",
        ]
    lines += [
        "            // R6：寄存器覆盖率纳入功能覆盖：在 env 的 build_phase 调",
        "            // uvm_reg::include_coverage(\"*\", UVM_CVR_ALL)（UVM 内建寄存器覆盖）。",
        "            lock_model();    // R1：映射在 build_phase 内锁死，运行期不许改",
        "        endfunction",
        "    endclass",
        "",
        "    //====== adapter：reg2bus / bus2reg（前门访问翻译层） =================",
        "    class %s_reg_adapter extends uvm_reg_adapter;" % _sv_ident(sys_name),
        "        `uvm_object_utils(%s_reg_adapter)" % _sv_ident(sys_name),
        "",
        "        function new(string name = \"%s_reg_adapter\");" % _sv_ident(sys_name),
        "            super.new(name);",
        "            supports_byte_enable = 0;    // 与总线 item 的 byte_en 支持一致",
        "            provides_responses   = 1;    // R3：driver 必须回送 response",
        "        endfunction",
        "",
        "        virtual function uvm_sequence_item reg2bus(const ref uvm_reg_bus_op rw);",
    ]
    if bus_item:
        lines += [
            "            %s tr;" % bus_item,
            "            tr = %s::type_id::create(\"tr\");" % bus_item,
            "            // 骨架未填写：按总线协议映射 rw.addr/rw.data/rw.kind/rw.byte_en。",
            "            // 例：tr.m_addr = rw.addr; tr.m_data = rw.data; tr.m_we = (rw.kind == UVM_WRITE);",
            "            `uvm_error(\"RAL\", \"reg2bus 未实现：按 env_doc/%s_ral_spec.md 前门策略补\")"
            % _sv_ident(sys_name),
            "            return tr;",
        ]
    else:
        lines += [
            "            // 骨架未填写：总线 item 类型未知（生成时未给 --bus-item）。",
            "            // 处置：加 --bus-item <dut>_item 重新生成，或把返回类型换成总线事务类并 import 其 package。",
            "            `uvm_error(\"RAL\", \"reg2bus 未实现：先确定总线事务类型\")",
            "            return null;",
        ]
    lines += [
        "        endfunction",
        "",
        "        virtual function void bus2reg(uvm_sequence_item bus_item, ref uvm_reg_bus_op rw);",
    ]
    if bus_item:
        lines += [
            "            %s tr;" % bus_item,
            "            if (!$cast(tr, bus_item)) begin",
            "                `uvm_fatal(\"RAL\", \"bus_item 不是 %s\")" % bus_item,
            "            end",
            "            // 骨架未填写：从总线 item 取地址/数据/方向/响应写回 rw。",
            "            rw.status = UVM_NOT_OK;",
        ]
    else:
        lines += [
            "            // 骨架未填写：从总线 item 取地址/数据/方向/响应写回 rw。",
            "            rw.status = UVM_NOT_OK;",
        ]
    lines += [
        "        endfunction",
        "    endclass",
        "",
        "    //====== predictor：从总线 monitor 更新镜像值（不要同时开 auto_predict） =====",
    ]
    if bus_item:
        lines += [
            "    class %s_reg_predictor extends uvm_reg_predictor #(%s);" % (
                _sv_ident(sys_name), bus_item),
        ]
    else:
        lines += [
            "    // 总线 item 类型未知时先用 uvm_sequence_item 占位；生成时给 --bus-item 可换成具体事务类型。",
            "    class %s_reg_predictor extends uvm_reg_predictor #(uvm_sequence_item);" % _sv_ident(sys_name),
        ]
    lines += [
        "        `uvm_component_utils(%s_reg_predictor)" % _sv_ident(sys_name),
        "",
        "        function new(string name = \"m_predictor\", uvm_component parent = null);",
        "            super.new(name, parent);",
        "        endfunction",
        "    endclass",
        "",
        "    // RAL 连接（env 的 build/connect_phase 调用，顺序不能反）：",
        "    //   1) model = <sys>_reg_block::type_id::create(\"m_reg_model\");",
        "    //   2) model.configure(null, \"\"); model.build();",
        "    //   3) adapter = <sys>_reg_adapter::type_id::create(\"m_reg_adapter\");",
        "    //   4) predictor.map = model.m_map; predictor.adapter = adapter;",
        "    //   5) monitor.mon_ap.connect(predictor.bus_in); model.set_auto_predict(0);",
        "    //   6) 未映射地址：前门访问返回 UVM_NOT_OK，测试里断言并报 CHECK/寄存器覆盖 bin。",
        "endpackage : %s_ral_pkg" % _sv_ident(sys_name),
        "",
        "`endif //%s" % guard,
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------- C 头文件生成


def _c_file_header(sys_name: str, dut: str, base_addr: int) -> str:
    command = ("python3 tools/gen_ral.py --sys-root <sys_root> --sys %s --dut %s"
               " --base-addr 0x%x --force" % (sys_name, dut, base_addr))
    return "\n".join([
        "/*========================================FILE_HEADER=====================================",
        " * Filename: regmodel/%s_regs.h" % sys_name,
        " * 维护角色: v_ral（生成物由总工具重生成；业务改动仍需人工确认）",
        " * %s（本文件由 %s 生成）" % (GENERATED_MARK, GENERATOR),
        " * 重生成命令（在 asic_verif_agent/ 下执行）：",
        " *   %s" % command,
        " *---------------------------------------------------------------------------------------",
        " * Description:",
        "        %s 寄存器 C 头文件：基地址/寄存器偏移/位域 mask 宏，命名风格参照" % sys_name,
        "        rggen-c-header（只参考不依赖）。供参考模型/C 比对模型（行 7）同源复用，",
        "        与 regmodel/%s_ral_pkg.sv 来自同一寄存器表。" % sys_name,
        " * 规格引用: env_doc/%s_ral_spec.md §地址映射与寄存器清单" % sys_name,
        " *---------------------------------------------------------------------------------------",
        " * 变更记录: %s 由 %s 生成" % (_today(), GENERATOR),
        "=========================================FILE_HEADER====================================*/",
        "",
    ])


def build_c_header(sys_name: str, dut: str, registers, base_addr: int = 0) -> str:
    """同一寄存器表的 C 头文件输出（rggen-c-header 命名风格）。"""
    prefix = _sv_ident(sys_name).upper()
    lines = [
        _c_file_header(sys_name, dut, base_addr),
        "#ifndef %s_REGS_H" % prefix,
        "#define %s_REGS_H" % prefix,
        "",
        "#include <stdint.h>",
        "",
        "#define %s_BASE_ADDR 0x%08x" % (prefix, base_addr & 0xFFFFFFFF),
        "",
    ]
    for reg in registers:
        reg_up = reg["name"].upper()
        lines.append("/*------ %s：偏移 0x%02x，位宽 %d，属性 %s ------*/" % (
            reg["raw_name"], reg["offset"], reg["width"], reg["access"]))
        lines.append("#define %s_%s_BYTE_OFFSET 0x%x" % (prefix, reg_up, reg["offset"]))
        lines.append("#define %s_%s_BYTE_WIDTH %d" % (
            prefix, reg_up, max(1, reg["width"] // 8)))
        for field in reg["fields"]:
            field_up = field["name"].upper()
            size = field["msb"] - field["lsb"] + 1
            mask = (((1 << size) - 1) << field["lsb"]) & 0xFFFFFFFF
            lines += [
                "#define %s_%s_%s_BIT_WIDTH %d" % (prefix, reg_up, field_up, size),
                "#define %s_%s_%s_BIT_OFFSET %d" % (prefix, reg_up, field_up, field["lsb"]),
                "#define %s_%s_%s_BIT_MASK 0x%x" % (prefix, reg_up, field_up, mask),
                "#define %s_%s_%s_RESET 0x%x" % (prefix, reg_up, field_up, field["reset"] & 0xFFFFFFFF),
            ]
        lines.append("")
    lines.append("typedef struct {")
    for reg in registers:
        lines.append("    uint32_t %s;    /* 0x%02x: %s */" % (
            reg["name"], reg["offset"],
            reg["description"] or reg["raw_name"]))
    lines += [
        "} %s_regs_t;" % _sv_ident(sys_name),
        "",
        "#endif /* %s_REGS_H */" % prefix,
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------- CSR 标准族用例骨架（W9）


# (kind, 公共层标准序列类, 用途说明)；与 tb_uvm_common v1.2 的标准寄存器检查族对应。
# uvm_tb_csr_base_seq 是 virtual 基类，不能直接 start——骨架只 extends 具体序列类。
CSR_SEQ_KINDS = (
    ("hw_reset", "uvm_tb_csr_hw_reset_seq", "复位后读全寄存器比对 RAL 复位值"),
    ("rw", "uvm_tb_csr_rw_seq", "前门写随机值读回，逐字段比对"),
    ("bit_bash", "uvm_tb_csr_bit_bash_seq", "逐位翻转写读回，暴露位间互扰"),
    ("aliasing", "uvm_tb_csr_aliasing_seq", "地址互扰：写脏一组寄存器后读回全部"),
)


def _csr_file_header(sys_name: str, dut: str, kind: str, seq_cls: str, purpose: str,
                     base_addr: int, emit_dir: str) -> str:
    command = ("python3 tools/gen_ral.py --sys-root <sys_root> --sys %s --dut %s"
               " --base-addr 0x%x --emit-csr-tests %s --force"
               % (sys_name, dut, base_addr, emit_dir))
    return "\n".join([
        "/*========================================FILE_HEADER=====================================",
        "# Filename: %s/%s_tc_csr_%s_test.sv" % (emit_dir, dut, kind),
        "# 维护角色: v_env（生成物由总工具重生成；排除登记/CASE-ID 等业务改动仍需人工确认）",
        "# 是否可综合：否",
        "# %s（本文件由 %s 生成）" % (GENERATED_MARK, GENERATOR),
        "# 重生成命令（在 asic_verif_agent/ 下执行）：",
        "#   %s" % command,
        "#-----------------------------------------------------------------------------------------",
        "# Description:",
        "        %s CSR 标准族用例（%s）：公共层 %s + 排除登记（uvm_tb_csr_excl）。" % (
            dut, purpose, seq_cls),
        "        寄存器表来自交付包 extracts/registers.json 或 env_doc/%s_ral_spec.md；" % sys_name,
        "        与 regmodel/%s_ral_pkg.sv 同源（同一张表，W9 闭环：有表必有 CSR 标准族用例）。" % sys_name,
        "# 规格引用: env_doc/%s_ral_spec.md §地址映射与寄存器清单" % sys_name,
        "#-----------------------------------------------------------------------------------------",
        "# 变更记录: %s 由 %s 生成" % (_today(), GENERATOR),
        "=========================================FILE_HEADER====================================*/",
        "",
    ])


def build_csr_tests(sys_name: str, dut: str, base_addr: int = 0,
                    emit_dir: str = "") -> dict:
    """CSR 标准族用例骨架（寄存器表非空才有资格调；表为空由调用方短路）。

    返回 {相对路径: 文本}，相对 sys_root；emit_dir 为相对 sys_root 的目录。
    命名口径取 tbgen 平台约定：文件 testbench/<dut>/tc/<dut>_tc_<x>_test.sv，
    类 <dut>_tc_<x>_test，extends <dut>_tc_base（其 extends uvm_tb_test_base）。
    """
    dut = dut or sys_name
    emit_dir = (emit_dir or "testbench/%s/tc" % dut).strip("/")
    dut_tok = _sv_ident(dut).upper()
    sys_tok = _sv_ident(sys_name)
    outputs = {}
    for kind, seq_cls, purpose in CSR_SEQ_KINDS:
        guard = "U_%s_TC_CSR_%s" % (dut_tok, kind.upper())
        cls = "%s_tc_csr_%s_test" % (dut, kind)
        lines = [
            _csr_file_header(sys_name, dut, kind, seq_cls, purpose, base_addr, emit_dir),
            "`timescale 1ns/1ps",
            "`ifndef %s" % guard,
            "`define %s" % guard,
            "",
            "`include \"%s_tb_pkg.sv\"" % dut,
            "",
            "import uvm_pkg::*;",
            "import tb_uvm_common_pkg::*;",
            "import %s_tb_pkg::*;" % dut,
            "import %s_ral_pkg::*;" % sys_tok,
            "",
            "// SPEC: env_doc/%s_ral_spec.md §地址映射与寄存器清单" % sys_name,
            "// CASE-ID: CASE-<DUT>-NNN（占位：按 vplan_doc/%s_case_plan.md 的用例行替换，" % sys_name,
            "//          VC7 核对口径：场景/类型列含 csr 且判据含 %s）" % seq_cls,
            "// DBG: RAL 前门访问失败 / 镜像值不一致（UVM_ERROR 计数，RESULT 协议判定）",
            "",
            "// %s（%s）。排除必须登记才有豁免（rules/ral.md：标准寄存器测试族必须跑、" % (purpose, seq_cls),
            "// 排除须登记）；缺省空排除表 = 全检查。",
            "class %s extends %s_tc_base;" % (cls, dut),
            "    `uvm_component_utils(%s)" % cls,
            "",
            "    function new(string name = \"%s\", uvm_component parent = null);" % cls,
            "        super.new(name, parent);",
            "    endfunction",
            "",
            "    virtual task run_phase(uvm_phase phase);",
            "        %s_reg_block  model;" % sys_tok,
            "        uvm_tb_csr_excl  excl;",
            "        string           excl_lines[$];",
            "",
            "        // 骨架未填写：RAL 模型通常并入 env（build 一次、用例引用）；",
            "        // 并入前骨架内建创建（<sys>_reg_block.build 内已 lock_model）。",
            "        model = %s_reg_block::type_id::create(\"m_reg_model\");" % sys_tok,
            "        model.configure(null, \"\");",
            "        model.build();",
            "",
            "        // 排除表装载位：一行一条 <寄存器/字段名模式> <测试类型列表> <skip|ro|mask>，",
            "        // 或整段 excl.load_text(...)；示例（去掉注释即生效）：",
            "        //   excl_lines.push_back(\"CTRL rw,bit_bash ro\");",
            "        //   excl_lines.push_back(\"*.status * mask\");",
            "        `TB_CSR_EXCL_CREATE(excl, \"m_csr_excl\");",
            "        `TB_CSR_EXCL_LOAD_LINES(excl, excl_lines);",
            "",
            "        // 第 4 参 null：寄存器访问走 RAL map 自带 sequencer；挂 env sequencer 时替换。",
            "        `TB_CSR_RUN(%s, model, excl, null)" % seq_cls,
            "    endtask",
            "endclass",
            "",
            "`endif //%s" % guard,
            "",
        ]
        outputs["%s/%s.sv" % (emit_dir, cls)] = "\n".join(lines)
    return outputs


# ---------------------------------------------------------------- 生成入口 / 重生成 diff


def build_outputs(sys_root: str, sys_name: str, dut: str = "", bus_item: str = "",
                  base_addr: int = 0, emit_csr_dir: str = ""):
    """解析 + 校验 + 产出全部生成物文本（不写盘）。

    emit_csr_dir 非空时附带产出 CSR 标准族用例骨架（W9）；寄存器表为空时
    load_registers 已抛 RalError，不会产出任何文件。
    返回 ({相对路径: 文本}, source, warnings, registers)；校验任一失败抛 RalError
    （「寄存器×字段」级错误），一个字节都不落盘。
    """
    registers, source = load_registers(sys_root, sys_name)
    normalized, warnings = build_registers(registers, sys_name)
    errors = validate_registers(normalized, base_addr=base_addr)
    if errors:
        raise RalError("寄存器表校验失败（拒绝生成）：\n  " + "\n  ".join(errors))
    outputs = {
        "regmodel/%s_ral_pkg.sv" % sys_name:
            build_ral_pkg(sys_name, dut or sys_name, normalized, bus_item=bus_item,
                          base_addr=base_addr),
        "regmodel/%s_regs.h" % sys_name:
            build_c_header(sys_name, dut or sys_name, normalized, base_addr=base_addr),
    }
    if emit_csr_dir:
        outputs.update(build_csr_tests(sys_name, dut or sys_name, base_addr=base_addr,
                                       emit_dir=emit_csr_dir))
    return outputs, source, warnings, normalized


# 产物头部「变更记录: YYYY-MM-DD」逐日变化，diff 比对前归一化。
_DATE_RE = re.compile(r"(变更记录:\s*)\d{4}-\d{2}-\d{2}")


def _normalize_for_diff(text: str) -> str:
    return _DATE_RE.sub(r"\1<DATE>", text)


def _parse_regen_options(text: str):
    """从产物头部的重生成命令回读 dut/bus_item/base_addr；无命令返回 None。"""
    matched = re.search(r"python3 tools/gen_ral\.py([^\n]*)", text or "")
    if not matched:
        return None
    options, tokens = {}, matched.group(1).split()
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token in ("--dut", "--bus-item", "--base-addr") and index + 1 < len(tokens):
            options[token] = tokens[index + 1]
            index += 2
        elif token == "--force":
            index += 1
        else:
            index += 1
    return options


def regen_diff(sys_root: str, sys_name: str) -> list:
    """重生成 diff 检查：产物重生成文本与现存文件比对（闸门 RAL6 用）。

    生成选项（dut/bus_item/base_addr）从现存 SV 产物头部的重生成命令回读。
    返回不一致或缺另一半的相对路径列表；无产物或头部无重生成命令返回 []。
    """
    sv_rel = "regmodel/%s_ral_pkg.sv" % sys_name
    sv_path = os.path.join(sys_root, sv_rel)
    if not os.path.isfile(sv_path):
        return []
    options = _parse_regen_options(_read_text(sv_path))
    if options is None:
        return []
    dut = options.get("--dut") or sys_name
    bus_item = options.get("--bus-item") or ""
    base_addr = _parse_int(options.get("--base-addr"), 0)
    outputs, _source, _warnings, _registers = build_outputs(
        sys_root, sys_name, dut, bus_item, base_addr)
    diffs = []
    for rel, text in outputs.items():
        path = os.path.join(sys_root, rel)
        if not os.path.isfile(path):
            diffs.append(rel)
            continue
        if _normalize_for_diff(_read_text(path)) != _normalize_for_diff(text):
            diffs.append(rel)
    return diffs


def _backup(path: str) -> str:
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    target = "%s.bak-%s" % (path, stamp)
    index = 1
    while os.path.exists(target):
        target = "%s.bak-%s_%d" % (path, stamp, index)
        index += 1
    shutil.copy2(path, target)
    return target


def generate(sys_root: str, sys_name: str, dut: str, bus_item: str = "",
             force: bool = False, base_addr: int = 0, emit_csr_dir: str = "") -> str:
    outputs, source, warnings, normalized = build_outputs(
        sys_root, sys_name, dut, bus_item, base_addr, emit_csr_dir=emit_csr_dir)
    for warning in warnings:
        print("警告：%s" % warning, file=sys.stderr)
    source_text = os.path.relpath(source, sys_root) if os.path.isabs(source) else source
    sv_path = os.path.join(sys_root, "regmodel", "%s_ral_pkg.sv" % sys_name)
    for rel, text in outputs.items():
        path = os.path.join(sys_root, rel)
        shown = os.path.relpath(path, sys_root)
        if os.path.isfile(path) and not force:
            print("跳过（已存在）：%s（要覆盖加 --force，会先备份）" % shown)
            continue
        if os.path.isfile(path):
            backup = _backup(path)
            print("备份 %s -> %s" % (shown, os.path.basename(backup)))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        print("写入 %s" % shown)
    print("生成完成（寄存器 %d 个，来源 %s；校验器通过）" % (len(normalized), source_text))
    if emit_csr_dir:
        csr_rels = [rel for rel in outputs if "_tc_csr_" in rel]
        print("CSR 标准族用例骨架 %d 份 -> %s（VC7 口径：场景/类型含 csr 且判据含标准序列类名）"
              % (len(csr_rels), emit_csr_dir))
    return sv_path


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="从交付包 registers.json 或 env_doc/<sys>_ral_spec.md 生成 UVM RAL 骨架")
    parser.add_argument("--sys-root", default=".", help="验证实例根目录（默认当前目录）")
    parser.add_argument("--sys", required=True, help="子系统名（如 timing_sys）")
    parser.add_argument("--dut", default="", help="DUT/模块名（hdl_path_root 与 bus item package 用；缺省同 --sys）")
    parser.add_argument("--bus-item", default="", help="总线事务类型（如 op_mac1_item；给了才生成具体 adapter）")
    parser.add_argument("--base-addr", default="0x0",
                        help="寄存器块基地址（C 头文件 <SYS>_BASE_ADDR 宏用；支持 0x 前缀，默认 0）")
    parser.add_argument("--emit-csr-tests", default="", dest="emit_csr_tests",
                        help="CSR 标准族用例骨架输出目录（相对 sys_root，如 testbench/<dut>/tc；"
                             "缺省不产出；寄存器表为空时整个生成失败、不产出）")
    parser.add_argument("--force", action="store_true", help="覆盖已存在文件（先备份）")
    args = parser.parse_args(argv)
    try:
        generate(args.sys_root, args.sys, args.dut or args.sys, args.bus_item,
                 args.force, base_addr=_parse_int(args.base_addr, 0),
                 emit_csr_dir=args.emit_csr_tests)
    except RalError as exc:
        print("错误：%s" % exc, file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print("错误：生成失败：%s" % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
