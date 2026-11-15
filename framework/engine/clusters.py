# 作者：vick
# 邮箱：ykun@yk9811.com

"""失败签名与聚类（纯函数）。

借鉴 sentinel-dv 的两个纯函数思路（上游开源项目，只读参考）：
`taxonomy_engine.py` 的 first-match-wins 有序规则分类、
`normalization/signatures.py` 的"归一化摘要 → SHA-256 签名"。规则内容按本
框架的日志协议定制（rules/sim.md 通过协议：RESULT : PASS/FAIL、
[CASE_START]/[CASE_END]、SEED_CRASH、UVM_ERROR/UVM_FATAL 计数为 0）。

输入是失败首错文本（case record 的 first_error.detail 或日志摘录），输出
category / tags / signature（归一化摘要的 sha256 前 16 位，同签名即同聚类）。
全部是无副作用的纯函数：不读台账、不写文件、不做 I/O——落点（写 case
record 与 R 号失败记录）分别在 script/framework.py 的 case record 路径与
framework/engine/runs.py 的 record_run。

兼容约定：旧 case record 无 category/tags/signature 字段时按首错文本现算，
字段照常工作、不需要迁移。
"""

import hashlib
import re

# 9 类有序分类（先专后泛），取值即分类名；"other" 是兜底，永远最后命中。
CATEGORIES = (
    "seed_crash",
    "uvm_fatal",
    "timeout",
    "assertion",
    "mismatch",
    "ral",
    "xprop",
    "env_error",
    "other",
)

# 签名摘要长度上限（截断保证超长日志也能得到稳定短签名）。
SUMMARY_MAX = 256

# 有序规则表：每类是 (category, 正则元组, 附加标签元组)。逐类按序匹配，
# first-match-wins；正则不区分大小写。规则锚定本框架日志协议与 rules/debug.md
# 的失败形态，而不是 sentinel-dv 的仿真器前缀表。
_CATEGORY_RULES = (
    # 1. seed crash：SEED_CRASH 行（driver 崩溃行 "seed=<s> test=<t> rc=<n>"）、
    #    仿真器段错误/核心转储。放最前：崩溃行的其他字样（UVM_FATAL、rc）不再细分。
    ("seed_crash",
     (r"\bseed_crash\b",
      r"seed=\S+.*\brc=[1-9]\d*",
      r"segmentation\s+fault",
      r"\bcore\s+dumped\b",
      r"simulator\s+(killed|crashed|terminated\s+abnormally)",
      r"\bcrash(ed|ing)?\b"),
     ("crash",)),
    # 2. UVM_FATAL：通过协议里 UVM_FATAL 计数非 0 即失败，且通常先于比对结论出现。
    ("uvm_fatal",
     (r"\buvm_fatal\b",
      r"\bfatal\b"),
     ("fatal",)),
    # 3. 超时：wall 上限（returncode 124）、phase/objection 超时、无活动看门狗。
    ("timeout",
     (r"\btime[- _]?out\b",
      r"\bwatchdog\b",
      r"超时",
      r"\bwall_timeout\b",
      r"no\s+activity\s+for",
      r"(objection|phase)\s+timeout",
      r"simulation\s+time\s+limit"),
     ("timeout",)),
    # 4. 断言：SVA / assert property 失败。
    ("assertion",
     (r"\bassertion\b",
      r"assert\s+property",
      r"\bsva\b",
      r"断言"),
     ("assertion",)),
    # 5. 比对失配：scoreboard/refm 比对、expected/got 不一致。
    ("mismatch",
     (r"\bmismatch\b",
      r"失配",
      r"比对(不一致|失败|错误)",
      r"\bexpected\b.{0,40}\bgot\b",
      r"\bgot\b.{0,40}\bexpected\b",
      r"\bactual\b.{0,40}\bexpected\b",
      r"\bscoreboard\b",
      r"\bscb\b",
      r"\brefm\b",
      r"参考模型",
      r"compare\s+(failed|error|mismatch)"),
     ("mismatch",)),
    # 6. RAL：寄存器模型/镜像/前后门访问类错误。
    ("ral",
     (r"\bral\b",
      r"reg_?model",
      r"register\s+model",
      r"\buvm_reg\b",
      r"\bmirror\b",
      r"backdoor|back\s+door",
      r"frontdoor|front\s+door",
      r"寄存器"),
     ("ral",)),
    # 7. X 态：x-propagation、metavalues、信号含 X/未知态。
    ("xprop",
     (r"\bx[- _]?propagation\b",
      r"\bx[- _]?check\b",
      r"\bmetavalu",
      r"\bcontains\s+x\b",
      r"1'bx",
      r"==\s*'?x\b",
      r"'\bx'\b",
      r"\bunknown\s+value\b",
      r"未知态",
      r"\bX\s*态\b"),
     ("xprop",)),
    # 8. 环境错误：平台/环境/基础设施形态（sentinel-dv 的 compile/elab/runtime
    #    在这里合并为"改环境侧"一类：编译错、elaboration 错、空指针、config_db
    #    未设置、连不上工具等——归属判定仍按 rules/debug.md 八类，人做）。
    ("env_error",
     (r"syntax\s+error",
      r"\bcompil",
      r"\belaborat",
      r"null\s+(object|pointer|deref)",
      r"\bnullderef\b",
      r"NoneType",
      r"uvm_config_db",
      r"config_db",
      r"\bnot\s+connected\b",
      r"\bnot\s+found\b",
      r"cannot\s+find",
      r"\bunresolved\b",
      r"out\s+of\s+memory",
      r"\blicense\b",
      r"import\s+error",
      r"runtime\s+error",
      r"环境错误",
      r"未找到",
      r"状态污染",
      r"\brace\b"),
     ("env_error",)),
)

# 兜底类在规则表之外：任何文本都命中。
_DEFAULT_CATEGORY = "other"

# UVM 报告前缀（兼容 "UVM_ERROR:" 与 "UVM_ERROR " 两种形态；后面的
# "@ 1200ns" 仿真时间戳留给 _SIM_TIME_RE 处理，不在这里吃掉）。
_UVM_PREFIX_RE = re.compile(
    r"^UVM_(INFO|WARNING|ERROR|FATAL)\s*:?\s*", re.IGNORECASE)

# 框架日志标记：[CASE_START]/[CASE_END] 只计数不改写摘要语义。
_CASE_MARK_RE = re.compile(r"\[(CASE_START|CASE_END)\]\s*", re.IGNORECASE)

# 仿真时间戳：@ 120ns / @ 1.25us（可变部分，进签名前去掉）。
_SIM_TIME_RE = re.compile(
    r"@\s*\d+(\.\d+)?\s*(fs|ps|ns|us|ms|s)\b:?", re.IGNORECASE)

# 墙钟时间戳：2026-11-06 22:14:56 / ISO 形态。
_WALL_TIME_RE = re.compile(
    r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2})?(\.\d+)?")

# Windows 盘符路径。
_WIN_PATH_RE = re.compile(r"[A-Za-z]:\\[^\s\"']+")

# 带源码/日志扩展名的路径（相对或绝对）。
_EXT_PATH_RE = re.compile(
    r"(?:\.{0,2}/)?(?:[\w.\-]+/)+[\w.\-]+\.(?:sv|svh|v|vh|py|f|log|json|xml|yaml)\b",
    re.IGNORECASE)

# 绝对 POSIX 路径（至少两段）。
_POSIX_PATH_RE = re.compile(r"(?<![\w/])(?:/[\w.\-]+){2,}(?![\w/])")

# 行号（line 56 / line:56 / .sv(56)）。
_LINE_NO_RE = re.compile(r"\bline\s*:?\s*\d+\b", re.IGNORECASE)

# 十六进制地址 / 数据。
_HEX_RE = re.compile(r"\b0x[0-9a-fA-F]+\b")

# seed（+SEED=101 / seed=101 / seed: 101）。
_SEED_RE = re.compile(r"\+?seed\s*[=:]\s*\d+", re.IGNORECASE)

# 剩余独立整数（数据宽度、计数、事务编号等可变部分，统一抹掉）。
_NUM_RE = re.compile(r"\b\d+\b")


def classify(text):
    """失败首错文本 → {"category", "tags", "reason"}。

    有序规则 first-match-wins：先专后泛，命中即返回。tags 首位是 category
    本身，后跟该类附加标签（如 mismatch 文本带 scb 时附 "scoreboard"）。
    兜底 "other" 永远命中，所以不会返回空分类。
    """
    message = str(text or "")
    tags = []
    for category, patterns, extra_tags in _CATEGORY_RULES:
        for index, pattern in enumerate(patterns):
            if re.search(pattern, message, re.IGNORECASE):
                tags.append(category)
                for tag in _extra_tags(category, extra_tags, message, index):
                    if tag not in tags:
                        tags.append(tag)
                return {"category": category, "tags": tags,
                        "reason": "RULE_%s#%d" % (category.upper(), index + 1)}
    return {"category": _DEFAULT_CATEGORY, "tags": [_DEFAULT_CATEGORY],
            "reason": "RULE_DEFAULT"}


def _extra_tags(category, extra_tags, message, index):
    """按类提取附加标签；提不出就只用规则表给的静态标签。"""
    tags = list(extra_tags)
    if category == "assertion":
        name = re.search(r"assertion\s+(?:failed|failure|violat\w*)?\s*[:：]?\s*"
                         r"\[?[\"']?([A-Za-z][\w\-]*)", message, re.IGNORECASE)
        if name and name.group(1).lower() not in ("failed", "failure", "in", "on"):
            tags.append("assert:%s" % name.group(1))
    if category == "mismatch":
        lowered = message.lower()
        if re.search(r"\bscoreboard\b|\bscb\b", lowered) and "scoreboard" not in tags:
            tags.append("scoreboard")
        if re.search(r"\brefm\b|参考模型", lowered):
            tags.append("refm")
    if category == "timeout" and re.search(r"\bwall_timeout\b", message, re.IGNORECASE):
        tags.append("wall")
    if category == "env_error" and index <= 2:
        # 编译/elaboration/语法层错标 compile，便于与运行期环境错误分开看。
        tags.append("compile")
    return tags


def normalize_summary(text, max_length=SUMMARY_MAX):
    """失败摘要归一化：去时间戳/路径/行号/seed/其余数字等可变部分。

    归一化后同源失败（不同 seed、不同时间、不同行号）得到同一摘要；摘要
    进签名前统一小写并压缩空白。返回值只用于签名与展示，不回写原文。
    """
    summary = str(text or "").strip()
    summary = _UVM_PREFIX_RE.sub("", summary)
    summary = _CASE_MARK_RE.sub("", summary)
    summary = _SIM_TIME_RE.sub("", summary)
    summary = _WALL_TIME_RE.sub("<TIME>", summary)
    summary = _WIN_PATH_RE.sub("<path>", summary)
    summary = _EXT_PATH_RE.sub("<path>", summary)
    summary = _POSIX_PATH_RE.sub("<path>", summary)
    summary = _LINE_NO_RE.sub("line N", summary)
    summary = _HEX_RE.sub("0xX", summary)
    summary = _SEED_RE.sub("seed=N", summary)
    summary = _NUM_RE.sub("N", summary)
    summary = " ".join(summary.split())
    if len(summary) > max_length:
        summary = summary[:max_length - 3] + "..."
    return summary


def failure_signature(text):
    """失败文本 → (category, tags, signature)。

    signature = sha256(category + 摘要) 前 16 位：同签名即同聚类，跨 run 稳定。
    """
    result = classify(text)
    summary = normalize_summary(text).strip().lower()
    digest = hashlib.sha256(
        "\x1f".join((result["category"], summary)).encode("utf-8")).hexdigest()
    return result["category"], result["tags"], digest[:16]


def case_failure_fields(text):
    """写 case record 用的字段：{"category", "tags", "signature"}。

    first_error.detail 为空时调用方不加字段（无失败首错不标类）。
    """
    category, tags, signature = failure_signature(text)
    return {"category": category, "tags": tags, "signature": signature}


def cluster_failures(messages, limit=5):
    """失败文本列表 → top 聚类列表（R 号失败记录的最小接入用）。

    每条文本独立分类签名后按签名聚桶，输出按（数量降序, 签名升序）排序的
    [{"signature", "category", "count"}]；limit 截取 top N。
    """
    buckets = {}
    for message in messages or []:
        detail = str(message or "").strip()
        if not detail:
            continue
        category, _tags, signature = failure_signature(detail)
        bucket = buckets.setdefault(signature, {"signature": signature,
                                                "category": category, "count": 0})
        bucket["count"] += 1
    clusters = sorted(buckets.values(), key=lambda item: (-item["count"],
                                                          item["signature"]))
    if limit:
        clusters = clusters[:limit]
    return clusters


def cluster_case_records(pairs, limit=10):
    """case records → 聚类视图（case cluster 命令与回归小结的数据源）。

    pairs 是 [(case_id, record)]；只聚有失败首错（first_error.detail 非空）的
    记录。旧记录没有 category/signature 字段时按首错文本现算（兼容），已有
    字段时直接采用（同 run 内口径一致）。返回：

        {"cases": 全部条数, "failures": 有首错条数, "groups": 聚类总组数,
         "clusters": top 聚类列表 [{signature, category, tags, count,
                                    representative, case_ids, summary}]}

    clusters 按（数量降序, 签名升序）排序，representative 取 case_id 字典序
    最小的一个（确定性，重复调用结果一致）。
    """
    buckets = {}
    cases = 0
    failures = 0
    for case_id, record in pairs or []:
        cases += 1
        record = record or {}
        detail = str((record.get("first_error") or {}).get("detail") or "").strip()
        if not detail:
            continue
        failures += 1
        category = str(record.get("category") or "")
        signature = str(record.get("signature") or "")
        if category and signature:
            category = category if category in CATEGORIES else _DEFAULT_CATEGORY
            tags = [str(tag) for tag in (record.get("tags") or [])]
        else:
            category, tags, signature = failure_signature(detail)
        bucket = buckets.setdefault(signature, {
            "signature": signature, "category": category, "tags": tags,
            "case_ids": [], "summary": normalize_summary(detail)})
        bucket["case_ids"].append(str(case_id))
    clusters = []
    for bucket in buckets.values():
        bucket["count"] = len(bucket["case_ids"])
        bucket["representative"] = sorted(bucket["case_ids"])[0]
        clusters.append(bucket)
    clusters.sort(key=lambda item: (-item["count"], item["signature"]))
    return {"cases": cases, "failures": failures, "groups": len(clusters),
            "clusters": clusters[:limit] if limit else clusters}
