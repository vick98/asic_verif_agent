#!/usr/bin/env python3
# 作者：vick
# 邮箱：ykun@yk9811.com

"""asic_verif_agent 命令入口。"""

import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
import time

_CODE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _CODE_ROOT)

from framework.engine import (
    EngineError, ITEM_KINDS, advance, commit_decision, record_run,
    set_module, status_report,
)
from framework.hosts.render import render
from framework.profile_run import (
    JOB_TERMINAL, create_job, find_job, job_now, list_jobs, read_job,
    run_other, run_sim, update_job,
)
from framework.state import (
    StateEncodingError, brief_report, init_sys, root_of, verify_state,
)
from framework.toolbox.fx import (
    FxError, add, addr_capacity, cmul, finish, fmt_s, golden_tol, latency, lift, line, mul, note_text,
    obs16, pack, parse_fmt, round_shr, run_chain, sac_shift, sat_bounds, shift, logical_shr, sub,
)


def _fmt(text):
    return parse_fmt(text)


def cmd_fx(args):
    try:
        if args.op == "mul":
            f1, f2 = _fmt(args.a), _fmt(args.b)
            result = mul(f1, f2)
            item = line("mul", "%s * %s" % (fmt_s(f1), fmt_s(f2)), result)
        elif args.op == "cmul":
            f1, f2 = _fmt(args.a), _fmt(args.b)
            result = cmul(f1, f2)
            item = line("cmul", "%s ** %s" % (fmt_s(f1), fmt_s(f2)), result)
        elif args.op == "add":
            f1, f2 = _fmt(args.a), _fmt(args.b)
            result = add(f1, f2)
            item = line("add", "%s + %s" % (fmt_s(f1), fmt_s(f2)), result)
        elif args.op == "sub":
            f1, f2 = _fmt(args.a), _fmt(args.b)
            result = sub(f1, f2)
            item = line("sub", "%s - %s" % (fmt_s(f1), fmt_s(f2)), result)
        elif args.op == "lift":
            result = lift(_fmt(args.a))
            item = line("lift", "lift %s" % fmt_s(_fmt(args.a)), result)
        elif args.op == "shift":
            src = _fmt(args.a)
            result = shift(src, args.n, shrink=args.shrink)
            expr = "%s >> %d%s" % (fmt_s(src), args.n, " shrink" if args.shrink else "")
            item = line("shift", expr, result)
        elif args.op == "sat":
            bounds = sat_bounds(_fmt(args.a), symmetric=args.symmetric)
            item = line("sat", "sat %s %s" % (fmt_s(_fmt(args.a)), bounds["mode"]), extra=bounds,
                        note=note_text("sat", bounds))
        elif args.op == "obs16":
            got = obs16(_fmt(args.a))
            item = line("obs16", "obs16 %s" % fmt_s(_fmt(args.a)), got["format"],
                        {"shift": got["shift"], "pad_low": got["pad_low"]})
        elif args.op == "pack":
            got = pack(args.widths)
            item = line("pack", "pack %s" % "+".join(str(w) for w in args.widths), extra=got,
                        note=note_text("pack", got))
        elif args.op == "addr":
            got = addr_capacity(args.depths, args.bits)
            item = line("addr", "addr %s bits=%d" % (args.depths, args.bits), extra=got,
                        note=note_text("addr", got))
        elif args.op == "round":
            if args.value is None:
                raise FxError("round 的输入要写成 --value <整数>，负数例如 --value -5")
            got = round_shr(args.value, args.n, args.mode)
            item = line("round", "round %d >> %d %s" % (args.value, args.n, args.mode),
                        extra={"value": got}, note=note_text("round", got))
        elif args.op == "tol":
            ref = _fmt(args.ref) if args.ref else None
            got = golden_tol(_fmt(args.a), args.lsb, ref)
            item = line("tol", "GOLDEN_TOL %s" % got["GOLDEN_TOL"], extra=got,
                        note=note_text("tol", got))
        elif args.op == "lshr":
            result = logical_shr(_fmt(args.a), args.n, shrink=args.shrink)
            item = line("lshr", "lshr %s >> %d" % (fmt_s(_fmt(args.a)), args.n), result)
        elif args.op == "chain":
            import json
            spec = json.loads(args.a)
            _env, rows = run_chain(spec["nodes"], spec["ops"])
            print("\n".join(row["text"] + "\nstamp: " + row["stamp"] for row in rows))
            return 0
        elif args.op == "latency":
            got = latency(args.cycles or [])
            item = line("latency", "latency %s" % (args.cycles or []), extra={"cycles": got},
                        note=note_text("latency", got))
        elif args.op == "sac":
            src, dst = _fmt(args.a), _fmt(args.b)
            n = sac_shift(src, dst)
            item = line("sac", "sac %s -> %s" % (fmt_s(src), fmt_s(dst)), extra={"shift": n},
                        note=note_text("sac", n))
        elif args.op == "finish":
            if not args.dest:
                raise FxError("finish 需要 --dest 给出目标容器，如 --dest \"<12,1,t>\"")
            src, dst = _fmt(args.a), _fmt(args.dest)
            got = finish(src, dst, args.n)
            item = line("finish", "finish %s >> %d half-up + sat -> %s"
                        % (fmt_s(src), args.n, fmt_s(dst)),
                        extra={"shift": got["shift"], "sat": got["sat"]},
                        note=note_text("finish", got))
        else:
            raise FxError("未知运算")
    except FxError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(item["text"])
    print("stamp: %s" % item["stamp"])
    return 0


def cmd_init(args):
    try:
        init_sys(root_of(), args.sys)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    print("已初始化 %s" % args.sys)
    return 0


def _subsystem_names():
    """仓库根下含 state.json 的子系统名（排除保留目录与隐藏目录）。"""
    from framework.state import RESERVED, SYS_NAME_RE
    root = root_of()
    names = []
    for name in sorted(os.listdir(root)):
        if name.startswith(".") or name in RESERVED or not SYS_NAME_RE.match(name):
            continue
        path = os.path.join(root, name)
        if os.path.isdir(path) and os.path.isfile(os.path.join(path, "state.json")):
            names.append(name)
    return names


def _subsystem_overview():
    """每个子系统的当前停点与等待开发者事项数（纯只读，复用 status_data）。"""
    from framework.engine import status_data
    rows = []
    for name in _subsystem_names():
        try:
            data = status_data(root_of(), name)
        except (FileNotFoundError, StateEncodingError) as exc:
            rows.append({"sys": name, "current": "", "current_stop": None,
                         "done": False, "human": 0, "error": str(exc)})
            continue
        current = data["current"]
        rows.append({
            "sys": name,
            "current": current["name"] if current else "",
            "current_stop": current["stop"] if current else None,
            "done": bool(data["done"]),
            "human": len(data["human"]),
        })
    return rows


def _render_subsystem_overview(rows):
    if not rows:
        return "仓库根下没有含 state.json 的子系统。"
    lines = ["仓库内子系统："]
    for row in rows:
        if row.get("error"):
            lines.append("%s：当前停点读取失败（%s）" % (row["sys"], row["error"]))
            continue
        current = row["current"] or "全部完成"
        human = ("有（%d 项）" % row["human"]) if row["human"] else "无"
        lines.append("%s：当前停点 %s；等待开发者 %s" % (row["sys"], current, human))
    return "\n".join(lines)


def cmd_status(args):
    try:
        if not args.sys:
            # 不带子系统名：列出仓库内全部子系统，不给单系统的长文。
            rows = _subsystem_overview()
            if getattr(args, "json", False):
                print(json.dumps(rows, ensure_ascii=False))
            else:
                print(_render_subsystem_overview(rows))
        elif getattr(args, "json", False):
            # 机器可读版：只打印一份 JSON（status_data 是纯只读结构），不混文本。
            from framework.engine import status_data
            print(json.dumps(status_data(root_of(), args.sys), ensure_ascii=False))
        elif getattr(args, "brief", False):
            # 只打印简报前两节（"需要你做的" + "自上一个里程碑以来"），
            # 供主持者在会话里引用，不复述长文。
            print(brief_report(root_of(), args.sys))
        else:
            print(status_report(root_of(), args.sys))
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


def cmd_state(args):
    """state.json 的只读校验入口。"""
    if args.action == "verify":
        ok, message = verify_state(root_of(), args.sys)
        print(message if ok else "校验失败：%s" % message)
        return 0 if ok else 1
    return 2


def cmd_advance(args):
    try:
        print(advance(
            root_of(), args.sys, args.stop, args.to,
            allow_violation=args.allow_violation,
            decision=args.decision or "",
        ))
    except (EngineError, FileNotFoundError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


def _table(headers, rows):
    lines = ["| %s |" % " | ".join(headers), "|%s|" % "|".join("---" for _ in headers)]
    for row in rows:
        lines.append("| %s |" % " | ".join("" if cell is None else str(cell) for cell in row))
    return lines


def _related_hint(sys_name, content, exclude=""):
    """列出与本次正文相近的既有裁决，提醒"同一内容不要开新号"。

    自动重合度只认字面，同义改写判不出来，所以这里用低阈值做提示，
    真正的判定留给主持者（rules/decision.md「一个内容一条裁决」）。
    """
    from framework.engine import content_overlaps
    from framework.state import load_state
    hits = [row for row in content_overlaps(load_state(root_of(), sys_name), content,
                                            threshold=0.2, limit=4)
            if row[1] != exclude]
    if not hits:
        return
    print("相近条目（同一内容请用 override 改写在原编号下，不要开新号）："
          + "；".join("%s 相近 %.0f%%" % (did, score * 100.0) for score, did, _ in hits))


def cmd_decision(args):
    try:
        from framework import flow
        from framework.state import load_state
        if args.action == "commit":
            if not args.kind:
                raise EngineError("decision commit 必须带 --kind，取 方向 / 数值 / 记录 之一")
            if args.kind == "记录" and not args.content.strip():
                raise EngineError("记录类入库必须带 --content 写明裁决正文")
            if args.kind in ("方向", "数值") and not (args.from_problem or args.source):
                raise EngineError(
                    "方向/数值类入库必须有点选来源：--from <待裁决问题号> --pick <选项>"
                    "（开发者点选），或 marks --harvest（开发者亲笔）")
            did = commit_decision(
                root_of(), args.sys, content=args.content, kind=args.kind,
                from_problem=args.from_problem, pick=args.pick or "",
                source=args.source or "", stop=args.stop or None, note=args.note or "",
                force=args.force, reason=args.reason or "",
            )
            print(did)
            hint = args.content
            if args.kind == "记录":
                # 记录类入库不要求来源，但正文疑似方向/数值类时提示（防夹带）。
                from framework.engine import record_kind_hints
                hints = record_kind_hints(root_of(), args.sys, hint)
                if hints:
                    print("提示：疑似方向或数值类（%s）——记录类不承载变更、"
                          "不级联，实质变更请走 problem add + commit --from/--pick"
                          % "；".join(hints))
            _related_hint(args.sys, hint, exclude=did)
        elif args.action == "list":
            state = load_state(root_of(), args.sys)
            pending = [item for item in state["problems"]
                       if item.get("open", True) and item.get("kind") == "待裁决"]
            lines = ["## 待裁决问题", ""]
            if not pending:
                lines.append("（无待裁决问题）")
            else:
                lines.extend(_table(["问题号", "停点", "问题原文", "候选"],
                                    [[item["id"], item.get("stop", ""), item.get("text", ""),
                                      "|".join(item.get("options") or []) or "—"]
                                     for item in pending]))
            titles = {str(stage): flow.stage_title(stage)
                      for stage in flow.stages()}
            lines += ["", "## 分阶段裁决", ""]
            rows = []
            for step, title in titles.items():
                for row in state["decisions"].get(step) or []:
                    rows.append([title, row["id"], row.get("kind", ""), row["content"],
                                 "已撤回" if row.get("withdrawn")
                                 else (row.get("source") or row.get("note", ""))])
            if not rows:
                lines.append("（暂无裁决）")
            else:
                lines.extend(_table(["阶段", "编号", "类别", "裁决内容", "来源/备注"], rows))
            print("\n".join(lines))
        elif args.action == "withdraw":
            from framework.engine import withdraw_decision
            print(withdraw_decision(
                root_of(), args.sys, args.id, from_problem=args.from_problem,
                pick=args.pick or "", source=args.source or "",
            ))
        elif args.action == "override":
            from framework.engine import override_decision
            print(override_decision(
                root_of(), args.sys, args.id, args.content, args.note or "",
                kind=args.kind or "", from_problem=args.from_problem,
                pick=args.pick or "", source=args.source or "",
            ))
        else:
            raise EngineError("尚未实现的裁决动作 %s" % args.action)
    except (EngineError, FileNotFoundError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


# `run --detach` 派生的后台进程入口。放在顶层选项区之外、也不写进 argparse：
# 父进程用它启动作业，用户只需要 `run <能力>` / `run wait` / `run jobs`。
HIDDEN_EXECUTE_JOB = "--_execute-job"


def _request_from_args(args):
    return {
        "scenario": args.scenario,
        "sys": args.sys,
        "module": args.module,
        "wave": args.wave,
        "coverage": args.coverage,
        "dry_run": args.dry_run,
        "compile_only": args.compile_only,
        "rtl": args.rtl,
        "lib": args.lib,
        "corner": args.corner,
        "seed": getattr(args, "seed", "") or "",
        "tc": getattr(args, "tc", "") or "",
        "wall": getattr(args, "wall", 3600) or 3600,
        "seeds": [s for s in (getattr(args, "seeds", "") or "").split(",") if s],
        "defines": list(getattr(args, "define", []) or []),
        "timeout_us": getattr(args, "timeout_us", "") or "",
        "no_sync": getattr(args, "no_sync", False),
        "no_record": bool(getattr(args, "no_record", False)),
        "top": getattr(args, "top", "") or "",
        "rtl_dir": getattr(args, "rtl_dir", "") or "",
        "sdc": getattr(args, "sdc", "") or "",
        "netlist": getattr(args, "netlist", "") or "",
        "sdf": getattr(args, "sdf", "") or "",
        # 轻运行档：缺省空串=full，行为不变；只对 sim 生效（run_other 忽略）。
        "stage": getattr(args, "stage", "") or "",
        # 迭代口径：本轮回归/收集绑定的迭代号与最终标志（sim/coverage）。
        "iteration": getattr(args, "iteration", "") or "",
        "final": bool(getattr(args, "final", False)),
        "no_junit": bool(getattr(args, "no_junit", False)),
    }


def _run_result(capability, req):
    """跑完一次运行（同步与后台共用的入口）：返回结果 dict，不打印不记录。"""
    if capability == "sim":
        return run_sim(req)
    return run_other(capability, req)


def _emit_result(capability, result, sys_name, record=True):
    """打印一次运行的结论并按需记运行记录；返回 (退出码, 运行记录号)。

    同步运行与后台作业共用这一段，`run wait` 的结论才与同步运行一致；
    运行记录只在这里写一次，`wait` 只读作业文件、不重复记录。
    """
    print(result["summary"])
    print("status: %s" % result["status"])
    if result.get("status") == "unavailable":
        # 剖面没有这项能力不是通过：退出码单独一档，按规则与裁决豁免路径处理。
        print("当前剖面未提供 %s，走规则与裁决豁免路径" % capability)
    if result.get("status") == "dry_run":
        return 0, ""
    record_id = ""
    if sys_name and record:
        record_id = record_run(root_of(), sys_name, result)
        print("已记入运行记录：%s" % record_id)
    elif not sys_name:
        # 缺 --sys 时静默不记录，等于把刚跑出来的证据丢掉，闸门随后只会说"缺运行记录"。
        print("提示：没有 --sys，本次运行未记入运行记录；要进闸门请加 --sys <子系统>",
              file=sys.stderr)
    if result.get("status") == "unavailable":
        return 3, record_id
    return (0 if result["status"] == "pass" else 1), record_id


def _detach_run(capability, req):
    """写作业文件并起后台进程，父进程立即返回作业号。"""
    root = root_of()
    sys_name = req.get("sys") or ""
    path, job = create_job(root, sys_name, capability, req, wall=req.get("wall") or 0)
    argv = [sys.executable, os.path.abspath(__file__), HIDDEN_EXECUTE_JOB, path]
    try:
        out_path = os.path.join(root, job["output"])
        with open(out_path, "w", encoding="utf-8") as out:
            # start_new_session：作业进独立会话、脱离控制终端，
            # 关终端时的 SIGHUP 不再顺带杀掉在跑的后台作业。
            subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=out,
                             stderr=subprocess.STDOUT, cwd=root,
                             env=os.environ.copy(), start_new_session=True)
    except OSError as exc:
        update_job(path, status="failed", finished_at=job_now(),
                   exit_code=1, error="后台进程启动失败：%s" % exc)
        print("后台进程启动失败：%s" % exc, file=sys.stderr)
        return 1
    print("后台作业已启动：%s" % job["id"])
    print("作业文件：%s" % job["job_file"])
    print("等待结果：python3 script/framework.py run wait --job %s" % job["id"])
    return 0


def _execute_job(job_file):
    """后台入口：完整跑一遍运行流程（含 record_run），结束回写作业文件。"""
    try:
        job = read_job(job_file)
    except (OSError, ValueError) as exc:
        print("读不到作业文件 %s：%s" % (job_file, exc), file=sys.stderr)
        return 2
    capability = job.get("capability") or ""
    req = dict(job.get("request") or {})
    try:
        update_job(job_file, status="running", pid=os.getpid(), started_at=job_now())
        result = _run_result(capability, req)
        code, record_id = _emit_result(capability, result, req.get("sys") or "",
                                       record=not req.get("no_record"))
        # 运行流程跑完但结论是 fail/error 时也记 failed：作业文件直接能看出这次没成。
        status = "done" if code in (0, 3) else "failed"
        update_job(job_file, status=status, finished_at=job_now(), exit_code=code,
                   record=record_id,
                   result={"capability": result.get("capability") or capability,
                           "status": result.get("status") or "error",
                           "summary": result.get("summary") or ""})
        return code
    except Exception as exc:  # 后台进程的兜底：异常也要在作业文件里留状态
        message = ("%s: %s" % (type(exc).__name__, exc)) if str(exc) else type(exc).__name__
        try:
            update_job(job_file, status="failed", finished_at=job_now(),
                       exit_code=1, error=message)
        except (OSError,):
            pass
        print("作业执行失败：%s" % message, file=sys.stderr)
        return 1


def _cmd_run_wait(args):
    """`run wait --job <id> [--timeout s]`：等到作业结束，打印与同步运行一致的结论。"""
    job_id = (getattr(args, "job", "") or "").strip()
    if not job_id:
        print("run wait 需要 --job <作业号>", file=sys.stderr)
        return 2
    root = root_of()
    path = find_job(root, job_id, args.sys or "")
    if not path:
        print("找不到作业 %s（用 run jobs 看现有作业）" % job_id, file=sys.stderr)
        return 1
    deadline = 0.0
    if getattr(args, "timeout", 0) and args.timeout > 0:
        deadline = time.monotonic() + float(args.timeout)
    while True:
        try:
            job = read_job(path)
        except (OSError, ValueError) as exc:
            print("读不到作业文件：%s" % exc, file=sys.stderr)
            return 1
        if job.get("status") in JOB_TERMINAL:
            break
        if deadline and time.monotonic() >= deadline:
            print("等待超时：作业 %s 仍在运行（状态 %s）；继续等用 run wait --job %s"
                  % (job_id, job.get("status") or "", job_id), file=sys.stderr)
            return 124
        time.sleep(0.1)
    result = job.get("result") or {}
    if result:
        print(result.get("summary") or "")
        print("status: %s" % (result.get("status") or "error"))
        if result.get("status") == "unavailable":
            print("当前剖面未提供 %s，走规则与裁决豁免路径" % (job.get("capability") or ""))
        if job.get("record"):
            print("已记入运行记录：%s" % job["record"])
        elif not job.get("sys"):
            print("提示：没有 --sys，本次运行未记入运行记录；要进闸门请加 --sys <子系统>",
                  file=sys.stderr)
        code = job.get("exit_code")
        return int(code) if code is not None else 0
    print("作业失败：%s" % (job.get("error") or "后台进程异常退出"), file=sys.stderr)
    return 1


def _cmd_run_jobs(args):
    """`run jobs [--sys <子系统>]`：列出作业状态摘要（新→旧）。"""
    jobs = list_jobs(root_of(), args.sys or "")
    if not jobs:
        print("（没有作业）")
        return 0
    rows = []
    for job in jobs:
        result = job.get("result") or {}
        rows.append([job.get("id", ""), job.get("capability", ""), job.get("status", ""),
                     job.get("started_at") or job.get("created_at") or "",
                     result.get("summary") or job.get("error") or ""])
    print("\n".join(_table(["作业", "能力", "状态", "开始时间", "结论"], rows)))
    return 0


def cmd_run(args):
    if args.target == "wait":
        return _cmd_run_wait(args)
    if args.target == "jobs":
        return _cmd_run_jobs(args)
    capability = args.target
    req = _request_from_args(args)
    if capability in ("selftest", "smoke", "gls", "regression"):
        req["scenario"] = "sys" if capability == "regression" else capability
        capability = "sim"
    if getattr(args, "detach", False):
        if not args.sys:
            print("run --detach 需要 --sys：作业文件落在 <子系统>/work/jobs/", file=sys.stderr)
            return 2
        if args.dry_run:
            print("run --detach 不与 --dry-run 同用：dry-run 立即出结论，不必后台执行",
                  file=sys.stderr)
            return 2
        return _detach_run(capability, req)
    result = _run_result(capability, req)
    code, _record = _emit_result(capability, result, args.sys,
                                 record=not getattr(args, "no_record", False))
    return code


def cmd_new_doc(args):
    from framework.flow import load, product_path
    from framework.gates.docs import PLACEHOLDER_TEXT, expected_chapters
    from framework.paths import project_root
    from framework.state import SYS_NAME_RE
    if not SYS_NAME_RE.match(args.sys):
        print("子系统名非法：%r" % args.sys, file=sys.stderr)
        return 1
    kind_line = "模块类型：group\n\n" if args.kind == "group" else ""
    if args.kind == "leaf":
        kind_line = "模块类型：leaf\n\n"
    stop = load()["by_id"].get(int(args.stop))
    if stop is None:
        print("没有停点 %s（停点号见 framework/flow_model.yaml）" % args.stop, file=sys.stderr)
        return 1
    # 停点 → 产物路径只读模型的 product: 字段；模块规格书按 --module 换文件名。
    rel = product_path(stop, args.sys)
    name = (args.name or "").strip()
    if name.endswith(".md"):
        name = name[:-3]
    if "/" in name:
        # 允许 --name 带子目录（如 env_doc/demo_env_arch）：目录产物停点
        # （product 以 / 结尾）没有单一的产物文件名，用实例相对路径直接定位。
        rel = name + ".md"
        name = ""
    elif name and not name.startswith(args.sys + "_"):
        name = "%s_%s" % (args.sys, name)
    if rel.endswith("/"):
        folder = rel[:-1]
        filename = (name + ".md") if name else (
            ("%s.md" % args.module) if args.module else ("%s_stop%d.md" % (args.sys, args.stop)))
        rel = os.path.join(folder, filename)
    elif name:
        rel = os.path.join(os.path.dirname(rel), name + ".md")
    elif args.module:
        rel = os.path.join(os.path.dirname(rel), "%s.md" % args.module)
    if not rel.endswith(".md"):
        print("new-doc 只用于 Markdown 文档产物：停点 %d 的产物是 %s"
              % (args.stop, rel), file=sys.stderr)
        return 1
    chapters = expected_chapters(rel, args.stop, kind_line, args.sys)
    lines = ["# %s" % os.path.basename(rel)[:-3], "", PLACEHOLDER_TEXT, ""]
    if kind_line:
        lines.append(kind_line.strip())
        lines.append("")
    for index, name in enumerate(chapters, 2):
        lines.extend(["## %d. %s" % (index, name), "", PLACEHOLDER_TEXT, ""])
    # 最终写入必须留在当前实例内。realpath 同时处理 `..`、绝对路径和
    # 实例内软链越界；commonpath 不能只检查字符串前缀。
    sys_root = os.path.realpath(os.path.join(project_root(), args.sys))
    path = os.path.realpath(os.path.join(sys_root, rel))
    if os.path.commonpath([sys_root, path]) != sys_root:
        print("产物路径越出验证实例：%s" % rel, file=sys.stderr)
        return 1
    # 不许无提示覆盖已写好的产物。已有实质内容（非空白）时拒绝，
    # 除非 --force；--force 先把原文件备份到
    # <sys>/.new_doc_backups/<文件名>.<时间戳>.bak，再写新模板。
    if os.path.exists(path):
        with open(path, "rb") as fh:
            existing = fh.read()
        if existing.strip():
            if not getattr(args, "force", False):
                print("已存在：%s" % path, file=sys.stderr)
                print("拒绝覆盖（文件保持原样）；确需重写请加 --force，"
                      "会先备份到 %s/.new_doc_backups/"
                      % os.path.join(project_root(), args.sys), file=sys.stderr)
                return 1
            import time
            backup_dir = os.path.join(project_root(), args.sys, ".new_doc_backups")
            os.makedirs(backup_dir, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            backup = os.path.join(backup_dir, "%s.%s.bak" % (os.path.basename(path), stamp))
            serial = 1
            while os.path.exists(backup):
                backup = os.path.join(
                    backup_dir,
                    "%s.%s-%d.bak" % (os.path.basename(path), stamp, serial))
                serial += 1
            with open(backup, "wb") as fh:
                fh.write(existing)
            print("原文件已备份：%s" % backup)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    print(rel)
    return 0


def cmd_hosts(_args):
    paths = render()
    print("已写入 %s" % ", ".join(paths))
    return 0


def cmd_iteration(args):
    """迭代台账（方案 §9.1/§11.2）：open / record / close / list。"""
    from framework.engine import iterations
    from framework.state import state_read, root_of as _root_of
    root = _root_of()
    if args.action == "list":
        state = state_read(root, args.sys)
        rows = state.get("iterations") or []
        if not rows:
            print("（无迭代）")
        for item in rows:
            print("%s %s 状态=%s 回归=%s 覆盖率=%s 用例=%s%s" % (
                item.get("id"), item.get("tier"), item.get("status"),
                item.get("regression") or "—", item.get("coverage") or "—",
                "、".join(item.get("cases") or []) or "—",
                ("；" + item.get("closed_evidence")) if item.get("closed_evidence") else ""))
        for line in iterations.next_steps(state):
            print(line)
        return 0
    cases = [c for c in (getattr(args, "cases", "") or "").split(",") if c.strip()]
    if args.action == "open":
        it = iterations.iteration_open(root, args.sys, args.tier, args.trigger,
                                       cases, note=args.note)
        print(it)
        return 0
    if args.action == "record":
        hits = [h for h in (args.hits or "").split(",") if h.strip()]
        gaps = [g for g in (args.gaps or "").split(",") if g.strip()]
        iterations.iteration_record(root, args.sys, args.id, regression=args.regression,
                                    coverage=args.coverage, hits=hits, gaps=gaps)
        print(args.id)
        return 0
    if args.action == "close":
        iterations.iteration_close(root, args.sys, args.id, args.evidence)
        print(args.id)
        return 0
    print("iteration 动作须为 open/record/close/list", file=sys.stderr)
    return 1






def cmd_case(args):
    """用例记录：list/record/replay/verify/cluster。cluster 只读台账，
    按 case records 聚失败签名。"""
    from framework.engine import inputs_digest
    from framework.engine.clusters import case_failure_fields
    from framework.state import sys_dir
    import json as _json
    base = sys_dir(root_of(), args.sys)
    cases = os.path.join(base, "cases")
    os.makedirs(cases, exist_ok=True)
    if args.action == "list":
        for fn in sorted(os.listdir(cases)):
            if fn.endswith(".json"):
                print(fn[:-5])
        return 0
    if args.action == "record":
        if not args.case_id or not args.test or not args.seed:
            print("case record 要 --case-id --test --seed", file=sys.stderr)
            return 1
        record = {
            "case_id": args.case_id,
            "test": args.test,
            "seed": args.seed,
            "regression": args.regression or "manual",
            "versions": {
                "tb": inputs_digest(root_of(), args.sys, capability="sim")[:16],
                "handoff": _read_text_sha(os.path.join(base, "input", "%s_handoff.yaml" % args.sys)),
            },
            "config": dict(item.split("=", 1) for item in (args.config or []) if "=" in item),
            "first_error": {"detail": args.first_error or ""},
        }
        # 失败签名：有首错才带 category/tags/
        # signature，同签名即同聚类；无首错不加字段（旧记录口径不变）。
        if record["first_error"]["detail"]:
            record.update(case_failure_fields(record["first_error"]["detail"]))
        path = os.path.join(cases, args.case_id + ".json")
        with open(path, "w", encoding="utf-8") as fh:
            _json.dump(record, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        print(path)
        return 0
    if args.action == "cluster":
        return _case_cluster(root_of(), args.sys, args)
    if args.action == "replay":
        if not args.case_id:
            print("case replay 要 --case-id", file=sys.stderr)
            return 1
        from tools import gen_replay
        rc = gen_replay.main(["--sys-root", base, "--case", args.case_id,
                              "--force"] + (["--dut", args.dut] if args.dut else []))
        if rc == 0:
            print("回放用例：%s" % os.path.join(cases, args.case_id + "_repro.sv"))
        return rc
    if args.action == "verify":
        print("case verify：请用 run sim --tc <test> --seed <seed> 复跑并比对 case record 的首错")
        return 0
    return 1


def _read_text_sha(path):
    import hashlib
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()[:16]
    except OSError:
        return ""


def cmd_ral_gen(args):
    from tools import gen_ral
    argv = ["--sys-root", os.path.join(root_of(), args.sys), "--sys", args.sys,
            "--dut", args.dut or args.sys]
    if args.bus_item:
        argv += ["--bus-item", args.bus_item]
    if getattr(args, "base_addr", ""):
        argv += ["--base-addr", args.base_addr]
    if getattr(args, "emit_csr_tests", ""):
        argv += ["--emit-csr-tests", args.emit_csr_tests]
    if args.force:
        argv.append("--force")
    return gen_ral.main(argv)


def _case_records(base):
    """<sys>/cases/ 下的 case record：[(case_id, record dict)]，坏文件跳过。"""
    import json as _json
    cases = os.path.join(base, "cases")
    if not os.path.isdir(cases):
        return []
    out = []
    for fn in sorted(os.listdir(cases)):
        if not fn.endswith(".json") or fn.endswith("_repro.json"):
            continue
        try:
            with open(os.path.join(cases, fn), encoding="utf-8") as fh:
                record = _json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(record, dict):
            out.append((fn[:-len(".json")], record))
    return out


def _case_cluster(root, sys_name, args):
    """case cluster：按 case records 聚失败签名。

    回归小结"先报 top 聚类再逐个排查"的数据源：输出聚类组（数量 + 代表失败
    case_id + 签名 + 归一化摘要），按数量降序取 top。只读台账，不改任何文件；
    旧记录没有 category/signature 字段时按首错文本现算（兼容）。
    """
    from framework.engine.clusters import cluster_case_records
    from framework.state import sys_dir
    base = sys_dir(root, sys_name)
    pairs = _case_records(base)
    run_ref = str(getattr(args, "run", "") or "").strip()
    if run_ref:
        pairs = [(cid, rec) for cid, rec in pairs
                 if str(rec.get("run_id") or "") == run_ref]
        if not pairs:
            print("R 号 %s 没有绑定 case record（--run 按 case record 的 run_id 过滤）"
                  % run_ref)
            return 0
    report = cluster_case_records(pairs, limit=max(1, int(args.top or 10)))
    header = "失败聚类：case %d 条，失败首错 %d 条，聚类 %d 组" % (
        report["cases"], report["failures"], report["groups"])
    if run_ref:
        header += "（run=%s）" % run_ref
    print(header)
    for rank, cluster in enumerate(report["clusters"], 1):
        print("%d. [%s] ×%d sig=%s 代表 %s"
              % (rank, cluster["category"], cluster["count"],
                 cluster["signature"], cluster["representative"]))
        if cluster.get("summary"):
            print("   摘要：%s" % cluster["summary"])
    return 0


def _replay_cmd_text(root, sys_name, ref):
    """从 case record 或 R 号运行记录生成一条**不执行**的复现命令文本。

    只生成字符串、只读台账，不写任何文件、不调任何执行面——与"入账运行
    只经 framework.py run"红线同构（Sentinel DV 的 dry-run replay 思路）。
    命令口径：单用例单 seed，先复现同一条首错（rules/debug.md replay 判据）。
    """
    from framework.state import load_state, sys_dir
    base = sys_dir(root, sys_name)
    ref = str(ref).strip()
    if _RUN_ID_RE.fullmatch(ref):
        run = next((r for r in load_state(root, sys_name).get("runs") or []
                    if r.get("id") == ref), None)
        if run is None:
            print("错误：运行记录 %s 不存在（先 case record，或核对 R 号）" % ref,
                  file=sys.stderr)
            return 1
        bound = [(cid, rec) for cid, rec in _case_records(base)
                 if str(rec.get("run_id") or "") == ref]
        if bound:
            print(_replay_cmd_from_case(sys_name, bound[0][1]))
            return 0
        if (run.get("capability") or "") != "sim":
            print("错误：%s 是 %s 运行记录，只支持给 sim 运行记录生成复现命令"
                  % (ref, run.get("capability") or "?"), file=sys.stderr)
            return 1
        scope = run.get("scope") or {}
        tc = str(scope.get("tc") or "")
        seeds = [str(s) for s in (scope.get("seeds") or []) if str(s)]
        seed = seeds[0] if seeds else str(scope.get("seed") or "")
        if not tc or not seed:
            print("错误：%s 没记到用例/seed（全量回归）：复现要落到单用例，"
                  "把 run_id 写进 cases/<case_id>.json 再 --repro-cmd <case_id>，"
                  "或直接 --repro-cmd <case_id> 指到 case record" % ref,
                  file=sys.stderr)
            return 1
        tokens = ["python3 script/framework.py", "run sim", "--sys", sys_name]
        scenario = str(scope.get("scenario") or "sys")
        if scenario not in ("", "sys"):
            tokens += ["--scenario", scenario]
        if scope.get("module"):
            tokens += ["--module", str(scope["module"])]
        tokens += ["--tc", tc, "--seed", seed]
        if scope.get("compile_only"):
            tokens.append("--compile-only")
        for define in scope.get("defines") or []:
            tokens += ["--define", str(define)]
        print(" ".join(tokens))
        return 0
    # case_id 形态：读 cases/<case_id>.json（复用 gen_replay 的字段校验）。
    from tools.gen_replay import ReplayError, load_record
    path = os.path.join(base, "cases", "%s.json" % ref)
    if not os.path.isfile(path):
        print("错误：找不到 case record：%s（--repro-cmd 接 cases/<case_id>.json 的 id 或 R 号）"
              % path, file=sys.stderr)
        return 1
    try:
        record = load_record(path)
    except ReplayError as exc:
        print("错误：%s" % exc, file=sys.stderr)
        return 1
    print(_replay_cmd_from_case(sys_name, record))
    return 0


def _replay_cmd_from_case(sys_name, record):
    """case record → 单用例复现命令文本。config 不进命令行（run 不直接承载），
    以注释跟在同一行后，贴进调试事项时一并留痕。"""
    tokens = ["python3 script/framework.py", "run sim", "--sys", sys_name,
              "--tc", str(record.get("test") or ""),
              "--seed", str(record.get("seed") or "")]
    command = " ".join(tokens)
    config = record.get("config") or {}
    if isinstance(config, dict) and config:
        pairs = "、".join("%s=%s" % (k, config[k]) for k in sorted(config))
        command += "  # config: %s（case record 记录的配置；宏类配置用 --define 透传）" % pairs
    return command


def cmd_replay_gen(args):
    # 注意：选项名不能叫 --cmd——主解析器 add_subparsers(dest="cmd") 占了这个
    # 名字，子命令的 --cmd 会把 namespace 里的子命令名冲掉。
    if getattr(args, "repro_cmd", ""):
        if getattr(args, "all", False) or getattr(args, "force", False):
            print("replay-gen --repro-cmd 只生成命令文本，不与 --all/--force 同用", file=sys.stderr)
            return 2
        return _replay_cmd_text(root_of(), args.sys, args.repro_cmd)
    from tools import gen_replay
    argv = ["--sys-root", os.path.join(root_of(), args.sys)]
    if args.case:
        argv += ["--case", args.case]
    if args.all:
        argv.append("--all")
    if args.dut:
        argv += ["--dut", args.dut]
    if args.force:
        argv.append("--force")
    return gen_replay.main(argv)


def cmd_tb_gen(args):
    from framework.tbgen import generate
    from framework.state import sys_dir
    for line in generate(sys_dir(root_of(), args.sys), args.sys, args.dut, force=args.force):
        print(line)
    return 0


# 交付包 id 的合法字符集（目标目录 <实例>/input/handoff/<pkg_id> 由它拼出）。
_PKG_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")

# 运行记录号（R 号）：replay-gen --repro-cmd 与证据引用共用同一口径。
_RUN_ID_RE = re.compile(r"R\d{3,}")


def _handoff_dst(base, pkg_id):
    """校验并返回交付包落点 <base>/input/handoff/<pkg_id>；非法抛 ValueError。

    pkg_id 取自不可信的 MANIFEST.yaml，直接拼路径会被 "../" 带出实例目录
    （后面紧跟 rmtree，等于任意目录删除）。双保险：
    ① 字符集白名单 ^[A-Za-z0-9._-]+$；
    ② commonpath 断言落点（绝对路径）位于 <base>/input/handoff 之下——
       白名单挡不住 ".."（它本身由合法字符组成），第二层兜住。
    """
    if not _PKG_ID_RE.match(pkg_id):
        raise ValueError("MANIFEST package_id 非法：%r（只允许字母数字 . _ -，"
                         "目标目录由它拼出，须挡住路径穿越）" % pkg_id)
    handoff_root = os.path.abspath(os.path.join(base, "input", "handoff"))
    dst = os.path.abspath(os.path.join(handoff_root, pkg_id))
    if os.path.commonpath([dst, handoff_root]) != handoff_root:
        raise ValueError("MANIFEST package_id 非法：%r（目标 %s 越出 input/handoff）"
                         % (pkg_id, dst))
    return dst


def _handoff_check_ids(level):
    """package check 要扫的停点集：flow 模型里 gates 含 handoff 的停点。

    停点枚举来自 flow_model.yaml（不在 CLI 层写死停点号）；每一档停点的
    最低包级别读 gates/handoff.py 的 STOP_NEEDS（plan/rtl/signoff 三档），
    包级别够到哪一档就检查哪些停点——与 scan 的 HD6 口径同一事实源。
    级别未知/非法按最低档处理，HD1 的"level 取值非法"仍由扫描报出。
    """
    from framework import flow
    from framework.gates import handoff as hd
    plan_rank = hd.LEVEL_ORDER["plan"]
    stops = [int(stop["id"]) for stop in flow.load()["stops"]
             if "handoff" in [str(g) for g in (stop.get("gates") or [])]]
    rank = hd.LEVEL_ORDER.get(str(level or ""), plan_rank)
    return [sid for sid in stops
            if hd.LEVEL_ORDER.get(hd.STOP_NEEDS.get(sid, ("plan",))[0],
                                  plan_rank) <= rank]


def cmd_package(args):
    """交付包：check/show/import/list。"""
    from framework.state import LOCK_FILE, state_read, sys_dir
    from framework.gates import handoff as hd

    root = root_of()
    base = sys_dir(root, args.sys)
    name = args.sys
    if args.action == "list":
        import glob
        pkg_root = os.path.join(base, "input", "handoff")
        for path in sorted(glob.glob(os.path.join(pkg_root, "*"))):
            if os.path.isdir(path):
                print(os.path.basename(path))
        return 0
    if args.action == "import":
        if not args.package:
            print("package import 要 --package <包目录>", file=sys.stderr)
            return 1
        import shutil
        src = os.path.abspath(args.package)
        import yaml as yamllib
        manifest_path = os.path.join(src, "MANIFEST.yaml")
        if not os.path.isfile(manifest_path):
            print("不是交付包（缺 MANIFEST.yaml）：%s" % src, file=sys.stderr)
            return 1
        with open(manifest_path, encoding="utf-8") as fh:
            manifest = yamllib.safe_load(fh) or {}
        pkg_id = str(manifest.get("package_id") or os.path.basename(src))
        try:
            dst = _handoff_dst(base, pkg_id)
        except ValueError as exc:
            # 校验在任何文件操作之前：越界路径一个字节都不许碰。
            print(exc, file=sys.stderr)
            return 1
        # rmtree/copytree/写导入声明全程持排他锁（与 state_txn 同一把
        # <实例>/.state.lock，同名即互斥）：并发导入或与状态写入互踩会
        # 复制出半包、导入声明指向不存在的目录。锁只在此处持有，用完即释。
        os.makedirs(base, exist_ok=True)
        lock_fh = open(os.path.join(base, LOCK_FILE), "a+")
        try:
            fcntl.flock(lock_fh, fcntl.LOCK_EX)
            import hashlib
            digest = hashlib.sha256(open(manifest_path, "rb").read()).hexdigest()
            spec = {
                "package": "handoff/%s" % pkg_id,
                "manifest_sha256": digest,
                "level": manifest.get("level") or args.level or "plan",
                "scope": args.scope or "module",
            }
            if args.dut:
                spec["dut"] = args.dut
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if os.path.isdir(dst):
                shutil.rmtree(dst)
            shutil.copytree(src, dst)
            with open(os.path.join(base, "input", "%s_handoff.yaml" % name),
                      "w", encoding="utf-8") as fh:
                yamllib.safe_dump(spec, fh, allow_unicode=True, sort_keys=False)
        finally:
            fcntl.flock(lock_fh, fcntl.LOCK_UN)
            lock_fh.close()
        print("已导入 %s → input/handoff/%s" % (pkg_id, pkg_id))
        return 0
    if args.action == "show":
        manifest, pkg_dir, findings = hd.load_handoff(base)
        if findings:
            for item in findings:
                print("%(rule)s %(where)s %(detail)s" % item)
            return 1
        print("package: %s" % manifest.get("package_id"))
        print("level: %s；items: %d；produced_at: %s"
              % (manifest.get("level"), len(manifest.get("items") or []),
                 manifest.get("produced_at")))
        for item in manifest.get("items") or []:
            print("  %-10s %s" % (item.get("kind"), item.get("path")))
        return 0
    if args.action == "check":
        state = state_read(root, name)
        manifest, pkg_dir, findings = hd.load_handoff(base)
        if findings:
            for item in findings:
                print("%(rule)s %(where)s %(detail)s" % item)
            return 1
        level = str(manifest.get("level") or "")
        check_ids = _handoff_check_ids(level)
        for sid in check_ids:
            findings.extend(hd.scan(root, name, {"id": sid}, state, base))
        if findings:
            for item in findings:
                print("%(rule)s %(where)s %(detail)s" % item)
            print("结论：失败（%d 项）" % len(findings))
            return 1
        print("结论：通过（%s，%s 级）" % (manifest.get("package_id"), level))
        return 0
    print("未知 package action", file=sys.stderr)
    return 1


def cmd_problem(args):
    from framework.engine import add_problem, close_problem, problem_defer
    from framework.state import load_state
    try:
        if args.action == "add":
            if not args.kind:
                print("problem add 必须带 --kind（阻断 / 待裁决）：问题类型只有两种，"
                      "阻断挡流程、待裁决等开发者点选", file=sys.stderr)
                return 1
            if not str(args.stop).strip():
                print("problem add 必须带 --stop，写明所属停点（见 framework/flow_model.yaml）",
                      file=sys.stderr)
                return 1
            print(add_problem(root_of(), args.sys, args.kind, args.stop, args.text, args.source,
                              options=args.options or "", blocks=args.blocks or ""))
        elif args.action == "defer":
            # 推迟不是裁决：问题保持打开，条件满足后 tick/status 重新列进需要开发者。
            print(problem_defer(root_of(), args.sys, args.id, args.until,
                                reason=args.reason or ""))
        elif args.action == "close":
            # 关闭靠证据（R号|审查记录|D号），不要终端（--confirm 已删）。
            print(close_problem(root_of(), args.sys, args.id, evidence=args.evidence or ""))
        else:
            for item in load_state(root_of(), args.sys)["problems"]:
                if not item.get("open", True):
                    continue
                extra = []
                if item.get("options"):
                    extra.append("候选=%s" % "|".join(item["options"]))
                if item.get("blocks"):
                    extra.append("阻塞=%s" % ",".join(str(b) for b in item["blocks"]))
                deferred = item.get("deferred") or {}
                if deferred:
                    extra.append("推迟至=%s" % (deferred.get("until") or "—"))
                print("%s %s 停点%s %s%s" % (
                    item["id"], item["kind"], item["stop"], item["text"],
                    ("（%s）" % "；".join(extra)) if extra else ""))
    except (EngineError, FileNotFoundError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


def _evidence_ref_text(entry):
    """把一条结构化证据 {kind, path, span, hash} 渲染成事项列表里的一小段。"""
    if entry.get("kind") == "run":
        return str(entry.get("path") or "")
    text = str(entry.get("path") or "")
    if entry.get("span"):
        text += ":行%d-%d" % (entry["span"][0], entry["span"][1])
    if entry.get("hash"):
        text += "（sha256 %s…）" % entry["hash"][:12]
    return text


def cmd_item(args):
    # 调试/综合优化事项。开、改、删不要确认语句；调试事项带侧别；
    # item end 即闭合；L2/L3 的人工背书在裁决入库上。
    from framework.engine import item_end, item_open, item_set
    from framework.state import load_state
    try:
        if args.action == "open":
            print(item_open(root_of(), args.sys, args.kind, args.text, side=args.side or ""))
        elif args.action == "set":
            print(item_set(root_of(), args.sys, args.id, args.text,
                           evidence=list(getattr(args, "evidence", []) or []),
                           spans=list(getattr(args, "evidence_span", []) or [])))
        elif args.action == "end":
            print(item_end(root_of(), args.sys, args.id, args.level,
                           sync=args.sync or "", decision=args.decision or ""))
        else:
            for it in load_state(root_of(), args.sys).get("items") or []:
                side = "，侧 %s" % it["side"] if it.get("side") else ""
                evidence = ("；证据：%s" % "、".join(it.get("evidence") or [])
                            if it.get("evidence") else "")
                refs = [t for t in (_evidence_ref_text(e)
                                    for e in it.get("evidence_ref") or []) if t]
                if refs:
                    evidence += ("；" if evidence else "；证据：") + "、".join(refs)
                print("%s %s%s %s；当前做法：%s；第 %d 轮%s"
                      % (it["id"], it["kind"], side, it["text"], it.get("approach") or "（未写）",
                         int(it.get("rounds") or 0), evidence))
    except (EngineError, FileNotFoundError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


def cmd_handoff(args):
    from framework.engine import set_handoff
    try:
        print(set_handoff(root_of(), args.sys, args.text))
    except (EngineError, FileNotFoundError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


def cmd_summary(args):
    from framework.engine import add_summary
    try:
        print(add_summary(root_of(), args.sys, args.text))
    except (EngineError, FileNotFoundError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


def cmd_review(args):
    stop = args.stop
    if args.action == "archive":
        from framework.engine import archive_review
        try:
            print(archive_review(root_of(), args.sys, stop, args.report, args.reason or ""))
            return 0
        except (EngineError, FileNotFoundError) as exc:
            print(exc, file=sys.stderr)
            return 1
    if args.action != "record":
        if not stop:
            print("review 要带 --stop <停点号>（或 review record 登记审查记录）", file=sys.stderr)
            return 1
        from framework.review_pack import review_text
        print(review_text(root_of(), args.sys, stop))
        return 0
    from framework.engine import review_record
    if not (args.report or "").strip():
        print("review record 要 --report report/<文件>.md（必填）：必须存在且晚于产物最后一次修改",
              file=sys.stderr)
        return 1
    if not (args.author or "").strip() or not (args.reviewer or "").strip():
        print("review record 要 --author <派工号> --reviewer <派工号>（两者必须不同）"
              "与 --report report/<文件>.md（必填，报告要晚于产物最后一次修改）",
              file=sys.stderr)
        return 1
    try:
        print(review_record(root_of(), args.sys, stop, module=args.module,
                            author=args.author, reviewer=args.reviewer,
                            findings=args.findings, blocking=args.blocking,
                            report=args.report or ""))
    except (EngineError, FileNotFoundError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


def cmd_tick(args):
    """两张清单 + 自动完成 + 复核恢复。只读 + 写事件，退出码恒 0。"""
    try:
        if getattr(args, "json", False):
            # 与普通 tick 同一事务：先推进到不动点，再把结果结构打成一份 JSON。
            from framework.engine import tick_data
            print(json.dumps(tick_data(root_of(), args.sys), ensure_ascii=False))
        else:
            from framework.engine import tick_report
            print(tick_report(root_of(), args.sys))
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


def cmd_trace(args):
    """需求追溯矩阵：默认打 Markdown，--json 输出机器可读结构。"""
    from framework.state import load_state, sys_dir
    from framework.trace import TraceMatrix
    root = root_of()
    try:
        state = load_state(root, args.sys)
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 1
    matrix = TraceMatrix(sys_dir(root, args.sys), state)
    if args.json:
        print(json.dumps(matrix.as_dict(), ensure_ascii=False))
    else:
        text = matrix.markdown()
        if getattr(args, "write", False):
            from framework.state import _atomic_write
            path = os.path.join(root, args.sys, "vplan_doc", "%s_trace_matrix.md" % args.sys)
            _atomic_write(path, text)
            print("追溯矩阵已生成：%s" % path)
        else:
            print(text, end="" if text.endswith("\n") else "\n")
    return 0


def cmd_milestone(args):
    """里程碑审阅包与确认/拒绝（MV3 要交互终端照抄）。"""
    from framework.engine import milestone_confirm, milestone_reject
    from framework.review_pack import milestone_report
    try:
        if args.action == "show":
            text = milestone_report(root_of(), args.sys, args.id)
            path = os.path.join(root_of(), args.sys, "milestone_%s.md" % args.id)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            print(text, end="" if text.endswith("\n") else "\n")
            print("审阅包已生成：%s" % path)
        elif args.action == "confirm":
            result = milestone_confirm(root_of(), args.sys, args.id,
                                       confirm=args.confirm or "", pick=args.pick or "")
            # 审阅包若已落盘，确认后重渲染，避免包内嵌的签核记录仍写“未确认”。
            path = os.path.join(root_of(), args.sys, "milestone_%s.md" % args.id)
            if os.path.isfile(path):
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(milestone_report(root_of(), args.sys, args.id))
            print(result)
        else:
            print(milestone_reject(root_of(), args.sys, args.id, args.reason,
                                   stop=args.stop or None))
    except (EngineError, ValueError, FileNotFoundError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


def cmd_doctor(args):
    if getattr(args, "mcp", False):
        # doctor --mcp 检查远端 eda-mcp 安装与工具；`dbg doctor` 同口径。
        from framework.doctor import run_mcp
        code, text = run_mcp()
        print(text)
        return code
    from framework.doctor import run_doctor
    code, text = run_doctor(ssh=args.ssh)
    print(text)
    return code


def cmd_dbg(args):
    """`dbg <sys> ...` / `dbg doctor` 的 CLI 入口。

    转发给 dbg.run_dbg(root, name, argv)，打印返回文本并按其退出码退出
    （0 成功 / 2 用法与校验错误 / 3 远端版本不一致）。
    run 显式传 subprocess.run：extract 与 npi open 里的 rsync 步骤直接调用
    注入的 run，run_dbg 缺省 None 会在 CLI 路径上炸，这里补齐（dbg.py 接口不动）。
    """
    import subprocess as _sp
    from framework.dbg import run_dbg
    argv = list(args.argv or [])
    name = ""
    if argv and argv[0] != "doctor":
        name, argv = argv[0], argv[1:]
    text, code = run_dbg(root_of(), name, argv, run=_sp.run)
    print(text)
    return code


def cmd_eda_mcp(args):
    """`eda-mcp install` 的 CLI 入口——同步镜像、安装到 EDA 主机并写 SOURCE_DIGEST。"""
    from framework.eda_mcp_deploy import install
    text, code = install(sync=not args.no_sync)
    sys.stdout.write(text if text.endswith("\n") else text + "\n")
    return code


def cmd_waive(args):
    from framework.engine import add_waiver
    try:
        # 豁免自动，只要裁决引用合法（忽略型 --confirm 已删）。
        print(add_waiver(root_of(), args.sys, args.rule, args.where, args.decision))
    except (EngineError, FileNotFoundError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


def cmd_marks(args):
    from framework.marks import harvest_marks, list_marks, marks_cap, marks_plan
    from framework.state import load_state
    if args.harvest:
        if not args.kind:
            print("marks --harvest 必须带 --kind（方向 / 数值 / 记录）："
                  "走查标记按原文直接入库，类别由主持者判定", file=sys.stderr)
            return 1
        if not args.stop:
            print("marks --harvest 必须带 --stop：它决定 D 号的阶段号与级联起点",
                  file=sys.stderr)
            return 1
        fresh, known = marks_plan(root_of(), args.sys)
        try:
            cap = marks_cap(load_state(root_of(), args.sys))
            done = harvest_marks(root_of(), args.sys, args.kind, args.stop)
        except EngineError as exc:
            print(exc, file=sys.stderr)
            return 1
        for did, line in done:
            print("%s ← %s" % (did, line))
        print("已收割 %d 条，已收割过 %d 条%s"
              % (len(done), len(known), ("，上限 %d 条" % cap) if cap else ""))
        for line in fresh[len(done):]:
            print("未收割（超过上限）：%s" % line)
    else:
        for line in list_marks(root_of(), args.sys):
            print(line)
    return 0


def cmd_gate(args):
    import json
    from framework.flow import DONE, PENDING, RUNNING
    from framework.gates.run import run_gates
    from framework.state import load_state
    try:
        state = load_state(root_of(), args.sys)
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 1
    # 缺省按"当前停点"检查：优先取进行中/已送审的最小停点号，
    # 否则取已完成的最大停点号。章节模型随停点渐进（chapters.yaml 的
    # stop_min/stop_max），裸跑 gate 不再默认按行 6 的完整模型报未来缺章。
    stop_id = args.stop
    if stop_id is None:
        active = [int(row["id"]) for row in state["stops"]
                  if row["state"] in (RUNNING, PENDING)]
        done = [int(row["id"]) for row in state["stops"]
                if row["state"] == DONE]
        stop_id = min(active) if active else (max(done) if done else 1)
    findings = run_gates(root_of(), args.sys, stop_id, state)
    blocking = [item for item in findings if item.get("level") != "hint"]
    if args.json:
        print(json.dumps({"stop": stop_id, "fail": len(blocking), "findings": findings}, ensure_ascii=False, indent=2))
        return 0 if not blocking else 1
    if not blocking:
        print("闸门通过（按停点 %d 检查）" % stop_id)
        return 0
    for item in findings:
        print("[%s] %s %s" % (item.get("rule", "?"), item.get("where", ""), item.get("detail", "")))
    print("失败项 %d（按停点 %d 检查）" % (len(blocking), stop_id))
    return 1


def cmd_module(args):
    try:
        print(set_module(root_of(), args.sys, args.row, args.name, args.state))
    except EngineError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


def cmd_golden(args):
    """参考数据登记与查看。行 10 闸门按它判"未登记/需重新生成"。"""
    from framework.engine import register_golden
    from framework.state import golden_records, load_state
    try:
        if args.action == "register":
            gid = register_golden(root_of(), args.sys, args.data, args.gen, args.inputs)
            print("%s（%s ← %s；输入 %s）"
                  % (gid, args.data, args.gen, "、".join(args.inputs) or "（无）"))
            return 0
        records = golden_records(load_state(root_of(), args.sys))
        if not records:
            print("（没有登记的参考数据）")
            return 0
        for row in records:
            print("%s %s ← %s；输入 %s；登记 %s；摘要 %s"
                  % (row["id"], row["data"], row["gen"], "、".join(row["inputs"]),
                     row["time"], str(row["digest"])[:12]))
    except (EngineError, FileNotFoundError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


def cmd_lock(args):
    """写权限台账：主持者据此协调多成员的写域；成员写前自查。

    协调机制，不是强制机制——宿主的文件工具不会被脚本拦住，
    成员按 `rules/team.md` 的口径在动手前 `lock check`。
    """
    from framework.locks import (
        LockError, cancel, check, grant, listing, renew, request, revoke, waiting,
    )
    root = root_of()
    try:
        if args.action == "grant":
            row = grant(root, args.to, args.task, args.paths, args.ttl, args.note)
            print("已授予 %s（任务：%s）：%s；限时 %g 分钟"
                  % (row["member"], "、".join(row["tasks"]),
                     "、".join(row["paths"]), row["ttl_minutes"]))
        elif args.action == "renew":
            row = renew(root, args.to, args.ttl)
            print("已续期 %s：%s；限时 %g 分钟"
                  % (row["member"], "、".join(row["paths"]), row["ttl_minutes"]))
        elif args.action == "revoke":
            revoke(root, args.to, args.path)
            print("已撤销 %s 的写权限%s"
                  % (args.to, ("：" + args.path) if args.path else ""))
        elif args.action == "request":
            row = request(root, args.to, args.task, args.paths, args.note)
            print("已排队 %s（任务：%s）：%s；等主持者授予（lock list 看队列与阻塞）"
                  % (row["member"], "、".join(row["tasks"]), "、".join(row["paths"])))
        elif args.action == "cancel":
            cancel(root, args.to)
            print("已取消 %s 的排队" % args.to)
        elif args.action == "check":
            allowed, why = check(root, args.to, args.path)
            print(("已授予：" if allowed else "未授予：") + why)
            return 0 if allowed else 1
        else:
            queue, dropped = waiting(root)
            rows, more = listing(root)
            dropped = list(dropped) + list(more)
            if dropped:
                print("（已自动释放 %d 条超时条目：%s）"
                      % (len(dropped), "、".join(str(item.get("member")) for item in dropped)))
            if queue:
                print("等待队列（按申请先后，先到的先授）：")
                for index, row in enumerate(queue, 1):
                    blocked = ("等 " + "、".join(row["blocked_by"])) if row["blocked_by"] \
                        else "可立即授予"
                    print("  %d. %s（任务：%s）→ %s；%s%s"
                          % (index, row["member"], "、".join(row["tasks"]),
                             "、".join(row["paths"]), blocked,
                             ("；备注：" + row["note"]) if row["note"] else ""))
            else:
                print("（等待队列为空）")
            if not rows:
                print("（当前没有有效写权限）")
                return 0
            for row in rows:
                print("%s（任务：%s）→ %s；剩余 %.0f 分钟%s"
                      % (row["member"], "、".join(row["tasks"]), "、".join(row["paths"]),
                         row["remaining_minutes"],
                         ("；备注：" + row["note"]) if row["note"] else ""))
    except (LockError, FileNotFoundError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


def selftest():
    """框架用例 + 并入的上游 eda-mcp 用例合并自检。

    上游测试只纳入 `toolchain/eda-mcp/tests/test_*.py`；`tests/integration/`
    需要真机（缺 `__init__.py`，`discover` 也不会误扫）。发现口径用
    `top_level_dir=tests_dir`（`tests/` 无 `__init__.py`，`-t .` 口径会
    ImportError），并把 `toolchain/eda-mcp` 与其 `src` 插进 `sys.path`
    供上游用例 `import eda_mcp`。
    """
    import unittest

    loader = unittest.defaultTestLoader
    suites = []
    start = os.path.join(_CODE_ROOT, "framework", "tests")
    suites.append(loader.discover(start, pattern="test_*.py", top_level_dir=_CODE_ROOT))

    up_root = os.path.join(_CODE_ROOT, "toolchain", "eda-mcp")
    up_tests = os.path.join(up_root, "tests")
    if os.path.isdir(up_tests):
        for path in (up_root, os.path.join(up_root, "src")):
            if path not in sys.path:
                sys.path.insert(0, path)
        suites.append(loader.discover(up_tests, pattern="test_*.py", top_level_dir=up_tests))

    result = unittest.TextTestRunner(verbosity=1).run(unittest.TestSuite(suites))
    if result.testsRun < 5:
        print("SELFTEST FAIL：只跑了 %d 条用例（少于 5），测试发现可能失效" % result.testsRun)
        return 1
    if result.wasSuccessful():
        print("SELFTEST PASS（%d 条用例）" % result.testsRun)
        return 0
    print("SELFTEST FAIL")
    return 1



def build_parser():
    """argparse 解析器：单独成函数，测试可在解析层面直接验 choices。"""
    parser = argparse.ArgumentParser(description="asic_verif_agent")
    sub = parser.add_subparsers(dest="cmd")

    p = sub.add_parser("init")
    p.add_argument("sys")

    p = sub.add_parser("status")
    p.add_argument("sys", nargs="?", default="",
                   help="不带时列出仓库内全部子系统（名字 / 当前停点 / 是否等待开发者）")
    p.add_argument("--brief", action="store_true",
                   help="只打印开发者简报前两节（需要你做的 + 自上一个里程碑以来）")
    p.add_argument("--json", action="store_true",
                   help="只输出机器可读 JSON：单系统是当前位置 + 两张清单结构，"
                        "不带 sys 时是各子系统一行结构的数组；纯只读，"
                        "与 --brief 同时给出时以 --json 优先")

    p = sub.add_parser("state")
    p.add_argument("action", choices=("verify",))
    p.add_argument("sys")

    p = sub.add_parser("advance")
    p.add_argument("sys")
    p.add_argument("--stop", type=int, required=True)
    p.add_argument("--to", required=True,
                   help="只保留两种真用法：进行中（主动重做退回）与 "
                        "已送审 --allow-violation（带违例送审）；"
                        "启动/普通送审/完成已由 tick 自动处理（其余调用不改状态）")
    p.add_argument("--allow-violation", action="store_true",
                   help="带违例送审（红线）：必须配 --decision <D号>")
    p.add_argument("--decision", default="",
                   help="--allow-violation 指向的已入库方向/数值裁决号")

    p = sub.add_parser("decision")
    p.add_argument("sys")
    p.add_argument("action", choices=("commit", "list", "withdraw", "override"),
                   help="两步链路：problem add --kind 待裁决 --options …登记问题，"
                        "commit --from <问题号> --pick <选项> 点选即入库")
    p.add_argument("--content", default="")
    p.add_argument("--note", default="")
    p.add_argument("--kind", default="", choices=("", "方向", "数值", "记录"))
    p.add_argument("--from", dest="from_problem", default="",
                   help="本次点选来源问题号（如 I003）：commit 及方向/数值类 override/withdraw 必填")
    p.add_argument("--pick", default="", help="开发者点选的候选（问题 --options 里的一个）")
    p.add_argument("--source", default="",
                   help="点选来源（marks --harvest 内部用 mark:<文件>:<行>）")
    p.add_argument("--stop", type=int, default=0,
                   help="停点：决定 D 号的阶段号与级联起点；缺省取问题的停点")
    p.add_argument("--force", action="store_true")
    p.add_argument("--reason", default="")
    p.add_argument("--id", default="")

    p = sub.add_parser("fx")
    p.add_argument("op", choices=("mul", "cmul", "add", "sub", "lift", "shift", "lshr", "sat", "obs16", "pack", "addr", "round", "tol", "latency", "sac", "chain", "finish"))
    p.add_argument("a", nargs="?")
    p.add_argument("b", nargs="?")
    p.add_argument("--n", type=int, default=0)
    p.add_argument("--shrink", action="store_true")
    p.add_argument("--dest", default="")
    p.add_argument("--symmetric", action="store_true")
    p.add_argument("--widths", type=int, nargs="*")
    p.add_argument("--depths", type=int, nargs="*")
    p.add_argument("--bits", type=int, default=0)
    p.add_argument("--mode", default="trunc", choices=("trunc", "half_up", "even"))
    p.add_argument("--cycles", type=int, nargs="*")
    p.add_argument("--lsb", type=int, default=1)
    p.add_argument("--ref", default="")
    p.add_argument("--value", type=int, default=None)

    p = sub.add_parser("run", help="运行工具能力；长任务用 --detach 后台跑，"
                                   "run wait / run jobs 看作业")
    p.add_argument("target", metavar="<capability|wait|jobs>",
                   choices=("sim", "selftest", "smoke", "gls", "regression",
                            "lint", "coverage", "wait", "jobs"),
                   help="能力取 sim/selftest/smoke/gls/regression/lint/coverage；"
                        "wait 等后台作业、jobs 列作业摘要")
    p.add_argument("--scenario", default="sys",
                   choices=("sys", "module", "selftest", "smoke", "gls"))
    p.add_argument("--sys", default="")
    p.add_argument("--module", default="")
    p.add_argument("--wave", default="off", choices=("off", "fsdb", "vcd"))
    p.add_argument("--coverage", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--compile-only", action="store_true")
    p.add_argument("--stage", default="", choices=("", "full", "compile", "elaborate", "list"),
                   help="sim 轻运行档：compile 只编译 / elaborate 编译+elaboration / "
                        "list 只列将执行的用例×seed 清单；缺省 full。轻档也记 R 号"
                        "（带 stage 标记），但不作全量口径证据")
    p.add_argument("--no-junit", action="store_true",
                   help="跳过 junit XML 派生物旁挂（缺省旁挂到 work/junit/<R号>.xml）")
    p.add_argument("--rtl", default="")
    p.add_argument("--lib", default="default")
    p.add_argument("--corner", default="typical",
                   choices=("typical", "slow", "fast", "typ", "min", "max"))
    p.add_argument("--seed", default="")
    p.add_argument("--tc", default="")
    p.add_argument("--wall", type=int, default=3600)
    p.add_argument("--seeds", default="")
    p.add_argument("--timeout-us", default="")
    p.add_argument("--define", action="append", default=[],
                   help="编译宏透传（可重复）：标识符或 标识符=值；值不含空白与 shell 元字符")
    p.add_argument("--iteration", default="",
                   help="sim 迭代口径（方案 §9.2）：本轮回归绑定的迭代号（IT-NNN），"
                        "进 scope.iteration 供 V13/V14 闸门与签核对账")
    p.add_argument("--final", action="store_true",
                   help="标记最终全量回归/最终覆盖率收集（签核只认 final 证据）")
    p.add_argument("--no-sync", action="store_true")
    p.add_argument("--no-record", action="store_true")
    p.add_argument("--top", default="")
    p.add_argument("--rtl-dir", default="")
    p.add_argument("--sdc", default="")
    p.add_argument("--netlist", default="")
    p.add_argument("--sdf", default="")
    p.add_argument("--detach", action="store_true",
                   help="后台执行：立即返回作业号，用 run wait --job <作业号> 取结论")
    p.add_argument("--job", default="", help="wait 用：作业号（--detach 打印的那个）")
    p.add_argument("--timeout", type=float, default=0,
                   help="wait 用：等待上限（秒），缺省一直等；超时退出码 124")

    sub.add_parser("hosts")
    p = sub.add_parser("tb-gen", help="按交付包 extracts 生成 UVM 平台骨架")
    p.add_argument("sys")
    p.add_argument("--dut", required=True)
    p.add_argument("--force", action="store_true")
    p = sub.add_parser("case", help="用例记录：list/record/replay/verify/cluster")
    p.add_argument("sys")
    p.add_argument("action", choices=("list", "record", "replay", "verify", "cluster"))
    p.add_argument("--case-id", default="")
    p.add_argument("--test", default="")
    p.add_argument("--seed", default="")
    p.add_argument("--regression", default="")
    p.add_argument("--config", action="append", default=[])
    p.add_argument("--first-error", default="")
    p.add_argument("--dut", default="")
    p.add_argument("--run", default="",
                   help="cluster 用：只聚绑定该 R 号的 case record（缺省聚全部）")
    p.add_argument("--top", type=int, default=10,
                   help="cluster 用：显示的聚类组数上限（按数量降序，缺省 10）")
    p = sub.add_parser("ral-gen", help="从交付包寄存器表生成 RAL 骨架")
    p.add_argument("sys")
    p.add_argument("--dut", default="")
    p.add_argument("--bus-item", default="")
    p.add_argument("--base-addr", default="",
                   help="C 头文件基址（如 0x40000000）；缺省不生成基地址宏")
    p.add_argument("--emit-csr-tests", default="",
                   help="CSR 标准族用例骨架输出目录（相对 <sys>，如 testbench/<dut>/tc；缺省不产出）")
    p.add_argument("--force", action="store_true")
    p = sub.add_parser("replay-gen", help="从 cases/*.json 生成回放用例骨架；"
                                           "--repro-cmd 只生成不执行的复现命令文本")
    p.add_argument("sys")
    p.add_argument("--case", default="")
    p.add_argument("--all", action="store_true")
    p.add_argument("--repro-cmd", default="",
                   help="干跑：从 cases/<case_id>.json 或 R 号运行记录生成一条**不执行**的"
                        "复现命令字符串（可直接贴进调试事项）；只读台账，不跑仿真、不写文件")
    p.add_argument("--dut", default="")
    p.add_argument("--force", action="store_true")
    p = sub.add_parser("package", help="交付包：check/show/import/list")
    p.add_argument("sys")
    p.add_argument("action", choices=("check", "show", "import", "list"))
    p.add_argument("--package", default="", help="import 用：交付包目录")
    p.add_argument("--level", default="", choices=("", "plan", "rtl", "signoff"))
    p.add_argument("--scope", default="", choices=("", "sys", "module"))
    p.add_argument("--dut", default="")
    p = sub.add_parser("new-doc")
    p.add_argument("sys")
    p.add_argument("--stop", type=int, required=True)
    p.add_argument("--module", default="")
    p.add_argument("--name", default="", help="产物文件名（目录产物用，如 env_arch）")
    p.add_argument("--kind", default="", choices=("", "leaf", "group"))
    p.add_argument("--force", action="store_true",
                   help="目标已有内容时覆盖，覆盖前先备份原文件")
    p = sub.add_parser("iteration",
                       help="迭代台账（方案 §9）：open 开轮 / record 登记回归与覆盖 / close 闭合 / list")
    p.add_argument("sys")
    p.add_argument("action", choices=("open", "record", "close", "list"))
    p.add_argument("--tier", default="", choices=("", "advanced", "enhanced", "directed"),
                   help="open 必填：迭代层级（进阶/增强/定向）")
    p.add_argument("--trigger", default="", help="open：触发来源（问题/缺陷/覆盖洞/计划）")
    p.add_argument("--cases", default="", help="open：新增/修改的 CASE-ID，逗号分隔")
    p.add_argument("--note", default="", help="open：备注")
    p.add_argument("--id", default="", help="record/close 用：迭代号 IT-NNN")
    p.add_argument("--regression", default="", help="record：本轮回归 R 号")
    p.add_argument("--coverage", default="", help="record：本轮覆盖率 R 号")
    p.add_argument("--hits", default="", help="record：新增有效命中，逗号分隔")
    p.add_argument("--gaps", default="", help="record：剩余覆盖洞（带归因），逗号分隔")
    p.add_argument("--evidence", default="", help="close 必填：闭合证据")
    p = sub.add_parser("problem")
    p.add_argument("sys")
    p.add_argument("action", choices=("add", "defer", "close", "list"))
    p.add_argument("--kind", default="", choices=("", "阻断", "待裁决"),
                   help="add 必填：阻断（挡流程）或待裁决（等开发者点选）")
    p.add_argument("--stop", default="")
    p.add_argument("--text", default="")
    p.add_argument("--source", default="")
    p.add_argument("--options", default="",
                   help="候选项，用 | 分隔（如 \"A|B|C\"）；带 options 的问题关闭须用裁决号")
    p.add_argument("--blocks", default="",
                   help="被阻塞的停点号，用 , 分隔（模块级阻塞暂不支持）；带 blocks 的问题关闭须用裁决号")
    p.add_argument("--id", default="")
    p.add_argument("--until", default="",
                   help="defer 用：推迟目标，停点号（模型里的停点）或里程碑号 MV1|MV2|MV3")
    p.add_argument("--reason", default="", help="defer 用：推迟原因")
    p.add_argument("--evidence", default="",
                   help="关闭证据：R号 | review:<停点>[/模块] | D号；带 options/blocks 的问题只能用 D号；须晚于问题登记时间")
    p = sub.add_parser("item")
    p.add_argument("sys")
    p.add_argument("action", choices=("open", "set", "end", "list"))
    # choices 由引擎的 ITEM_KINDS 推导（保留空串 = list 等动作不带 --kind），
    # 不在 CLI 层另写一份会漂移的种类表。
    p.add_argument("--kind", default="", choices=("",) + tuple(ITEM_KINDS),
                   help="事项种类：%s" % " / ".join(ITEM_KINDS))
    p.add_argument("--side", default="",
                   choices=("", "tb", "rtl", "refm", "env", "spec", "constraint", "golden", "vplan"),
                   help="调试事项的退回侧：tb=测试平台、rtl=设计、spec=规格")
    p.add_argument("--text", default="")
    p.add_argument("--id", default="")
    p.add_argument("--evidence", action="append", default=[],
                   help="证据（路径或 R 号，可重复，累加去重）")
    p.add_argument("--evidence-span", action="append", default=[], dest="evidence_span",
                   help="证据行区间 <起>-<止>（套用本次给的文件型证据）或 <路径>:<起>-<止>，"
                        "可重复；引擎对文件型证据算 sha256，把 {kind,path,span,hash} 落进事项")
    p.add_argument("--level", default="", choices=("", "L0", "L1", "L2", "L3"),
                   help="收尾级别，缺省 L0")
    p.add_argument("--sync", default="",
                   help="收尾时写明回修了哪一章；只用于当次检查，不落库")
    p.add_argument("--decision", default="",
                   help="L2/L3 收尾必须指向已入库的结构或方案裁决（D 号）")
    p = sub.add_parser("handoff")
    p.add_argument("sys")
    p.add_argument("action", choices=("set",))
    p.add_argument("--text", required=True)
    p = sub.add_parser("summary")
    p.add_argument("sys")
    p.add_argument("action", choices=("add",))
    p.add_argument("--text", required=True)
    p = sub.add_parser("review")
    p.add_argument("sys")
    p.add_argument("action", nargs="?", default="", choices=("", "record", "archive"))
    p.add_argument("--stop", type=int, default=0)
    p.add_argument("--module", default="")
    p.add_argument("--author", default="", help="作者派工号（与审查者必须不同）")
    p.add_argument("--reviewer", default="", help="审查者派工号（与作者必须不同）")
    p.add_argument("--blocking", type=int, default=None,
                   help="可选：阻断发现数；给了就与报告发现表解析结果比对，不一致直接拒")
    p.add_argument("--findings", type=int, default=None,
                   help="可选：发现数；给了就与报告发现表数据行数比对，不一致直接拒")
    p.add_argument("--report", default="",
                   help="审查报告 report/<文件>.md（review record/archive 必填）")
    p.add_argument("--reason", default="", help="review archive：处置结论")
    p = sub.add_parser("doctor")
    p.add_argument("--ssh", action="store_true")
    p.add_argument("--mcp", action="store_true",
                   help="检查远端 eda-mcp 安装与工具（SOURCE_DIGEST 一致性、"
                        "远端 doctor、workspace_root、fsdbq）；dbg doctor 同口径")
    p = sub.add_parser("dbg", help="EDA MCP 观察面封装：dbg <sys> waves|signals|wave|"
                                   "value|extract|npi ...；dbg doctor 同 doctor --mcp")
    p.add_argument("argv", nargs=argparse.REMAINDER, metavar="...",
                   help="<子系统名> 或 doctor 打头，其后参数原样转给 dbg（不写 state.json）")
    p = sub.add_parser("eda-mcp",
                       help="把 toolchain/eda-mcp 安装到 EDA 主机并写 SOURCE_DIGEST（版本比对用）")
    p.add_argument("action", choices=("install",))
    p.add_argument("--no-sync", action="store_true",
                   help="不先同步镜像，直接用当前镜像状态安装（缺省会先同步）")
    p = sub.add_parser("tick")
    p.add_argument("sys", help="两张清单（可推进的工作 / 需要开发者），每个工作包后跑一次")
    p.add_argument("--json", action="store_true",
                   help="只输出机器可读 JSON：动作摘要 + 两张清单结构；"
                        "与普通 tick 一样推进状态")
    p = sub.add_parser("trace",
                       help="需求追溯矩阵：输入要点→节点→模块→测试要点→用例→最近全量回归")
    p.add_argument("sys")
    p.add_argument("--json", action="store_true",
                   help="输出机器可读 JSON（矩阵行、统计、未覆盖清单、提示与最近全量回归）")
    p.add_argument("--write", action="store_true",
                   help="原子重生成 vplan_doc/<sys>_trace_matrix.md（生成物，请勿手改）")
    p = sub.add_parser("milestone")
    p.add_argument("sys")
    p.add_argument("action", choices=("show", "confirm", "reject"))
    p.add_argument("--id", required=True, help="里程碑号 MV1|MV2|MV3（milestones: 表里声明的）")
    p.add_argument("--confirm", default="",
                   help="MV3（terminal: true）签核的确认原话，交互终端照抄")
    p.add_argument("--pick", default="",
                   help="MV1/MV2 的点选来源：必须 --pick 通过（来自主持者的点选工具）")
    p.add_argument("--reason", default="",
                   help="reject 必填：不通过的理由，转成问题登记")
    p.add_argument("--stop", type=int, default=0,
                   help="reject 指定退回的停点号（缺省取最早一个有问题的覆盖停点）")
    p = sub.add_parser("waive")
    p.add_argument("sys")
    p.add_argument("action", choices=("add",))
    p.add_argument("--rule", required=True)
    p.add_argument("--where", required=True)
    p.add_argument("--decision", required=True,
                   help="引用的已入库方向/数值裁决号（点选入库）")
    p = sub.add_parser("marks")
    p.add_argument("sys")
    p.add_argument("--harvest", action="store_true",
                   help="按原文直接入库（来源记 mark 文件:行）；需 --kind 与 --stop")
    p.add_argument("--kind", default="", choices=("", "方向", "数值", "记录"))
    p.add_argument("--stop", type=int, default=0)
    p = sub.add_parser("gate")
    p.add_argument("sys")
    p.add_argument("--stop", type=int, default=None,
                   help="缺省按当前停点检查（进行中/已送审的最小停点，否则已完成的最大停点）")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("module")
    p.add_argument("sys")
    from framework.flow import module_rows as _module_rows
    p.add_argument("--row", required=True, choices=tuple(_module_rows()),
                   help="模块行（由模型 review: 推导，当前 %s）" % " / ".join(_module_rows()))
    p.add_argument("--name", required=True)
    p.add_argument("--state", required=True, choices=("退回",),
                   help="只接受 退回：模块清单由文件推导、通过态由证据推导，"
                        "不再手工登记（要标通过请改证据：lint 记录、review record 或闸门）")

    p = sub.add_parser("golden")
    p.add_argument("sys")
    p.add_argument("action", choices=("register", "list"),
                   help="register：登记参考数据的生成脚本与输入；list：看已登记记录")
    p.add_argument("--data", default="",
                   help="产物路径（testbench/<dut>/data/<文件>）")
    p.add_argument("--gen", default="", help="生成脚本路径")
    p.add_argument("--inputs", nargs="*", default=[], help="生成脚本读的输入路径")

    p = sub.add_parser("lock",
                       help="写权限台账（协调机制，非强制）：主持者授予/续期/撤销成员写哪些文件或目录")
    p.add_argument("action", choices=("grant", "list", "renew", "revoke", "check",
                                      "request", "cancel"),
                   help="grant 主持者授予；renew 续期；revoke 撤销（任务完成即撤销）；"
                        "check 写前自查（退出码 0 = 已授予）；request 成员排队申请；"
                        "cancel 撤销申请；list 看板（等待队列 + 已授予）")
    p.add_argument("--to", default="", help="成员标识（派工时用的名字）")
    p.add_argument("--task", default="", help="任务名：同一成员的路径并入同一条")
    p.add_argument("--paths", nargs="*", default=[],
                   help="文件路径，或以 / 结尾的目录；仓库里已存在的目录也按目录处理")
    p.add_argument("--path", default="", help="check / revoke 用的单个路径")
    p.add_argument("--ttl", type=float, default=None,
                   help="限时（分钟），缺省 30；超时自动释放，要继续写须由主持者续期")
    p.add_argument("--note", default="", help="备注（为什么授予，便于回溯）")

    sub.add_parser("selftest")
    return parser


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    # 隐藏入口：`run --detach` 起的后台进程走这里，不进 argparse（帮助里不暴露）。
    if argv and argv[0] == HIDDEN_EXECUTE_JOB:
        if len(argv) != 2:
            print("用法：%s <作业文件>" % HIDDEN_EXECUTE_JOB, file=sys.stderr)
            return 2
        return _execute_job(argv[1])
    parser = build_parser()
    args = parser.parse_args(argv)
    # problem add 的 --kind 是必填。同一个 problem parser 还承载 defer/close/list，
    # argparse 的 required=True 会连带要求它们也带 --kind，所以在这里按动作补校验
    # （parser.error 给标准的用法报错与退出码）。
    if args.cmd == "problem" and getattr(args, "action", "") == "add" \
            and not getattr(args, "kind", ""):
        parser.error("problem add 必须带 --kind（阻断 / 待裁决）：问题类型只有两种")
    dispatch = {
        "init": cmd_init,
        "status": cmd_status,
        "state": cmd_state,
        "advance": cmd_advance,
        "decision": cmd_decision,
        "fx": cmd_fx,
        "run": cmd_run,
        "hosts": cmd_hosts,
        "tb-gen": cmd_tb_gen,
        "case": cmd_case,
        "ral-gen": cmd_ral_gen,
        "replay-gen": cmd_replay_gen,
        "package": cmd_package,
        "new-doc": cmd_new_doc,
        "problem": cmd_problem,
        "item": cmd_item,
        "handoff": cmd_handoff,
        "summary": cmd_summary,
        "review": cmd_review,
        "doctor": cmd_doctor,
        "dbg": cmd_dbg,
        "eda-mcp": cmd_eda_mcp,
        "tick": cmd_tick,
        "trace": cmd_trace,
        "iteration": cmd_iteration,
        "milestone": cmd_milestone,
        "waive": cmd_waive,
        "marks": cmd_marks,
        "gate": cmd_gate,
        "module": cmd_module,
        "golden": cmd_golden,
        "lock": cmd_lock,
        "selftest": lambda _args: selftest(),
    }
    handler = dispatch.get(args.cmd)
    if handler is None:
        parser.print_help()
        return 2
    try:
        return handler(args)
    except StateEncodingError as exc:
        # 编码类错误在落盘前就抛出，这里只负责给一行可读报错。
        print(exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
