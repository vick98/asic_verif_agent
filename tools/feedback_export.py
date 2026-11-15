#!/usr/bin/env python3
# 作者：vick
# 邮箱：ykun@yk9811.com

"""把失败用例整理成 V2D 缺陷复现包（feedback/<F-id>/）。

只传证据与结论，不传完整 TB/模型：case record、repro、首错、版本摘要、影响面。
"""

import argparse
import datetime
import hashlib
import json
import os
import shutil
import sys

import yaml


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description="导出 V2D 缺陷复现包")
    parser.add_argument("--sys-root", required=True, help="验证实例根目录")
    parser.add_argument("--case", required=True, help="case id（cases/<id>.json）")
    parser.add_argument("--out", default="", help="输出根（缺省 <sys-root>/feedback）")
    parser.add_argument("--impact", default="", help="影响功能点/用例/覆盖 bin（一句话）")
    parser.add_argument("--wave", default="", help="可选波形路径")
    args = parser.parse_args(argv)

    base = os.path.abspath(args.sys_root)
    case_path = os.path.join(base, "cases", args.case + ".json")
    if not os.path.isfile(case_path):
        print("case record 不存在：%s" % case_path, file=sys.stderr)
        return 1
    with open(case_path, encoding="utf-8") as fh:
        record = json.load(fh)
    fid = "F-%s" % args.case
    out = os.path.join(args.out or os.path.join(base, "feedback"), fid)
    os.makedirs(out, exist_ok=True)
    items = []

    def add(src, rel):
        dst = os.path.join(out, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        items.append({"path": rel, "sha256": sha256(dst), "size": os.path.getsize(dst)})

    add(case_path, "case_record.json")
    for suffix in ("_repro.sv", ".mem"):
        path = os.path.join(base, "cases", args.case + suffix)
        if os.path.isfile(path):
            add(path, os.path.basename(path))
    if args.wave and os.path.isfile(args.wave):
        add(args.wave, os.path.basename(args.wave))
    impact = os.path.join(out, "impact.md")
    with open(impact, "w", encoding="utf-8") as fh:
        fh.write("# 缺陷复现包 %s\n\n## 2. 首错\n\n- %s\n\n## 3. 影响面\n\n- %s\n\n"
                 "## 4. 复现\n\n- `python3 script/framework.py case <sys> replay --case-id %s`\n"
                 "- 同 seed/配置重跑，比对首错是否一致。\n"
                 % (fid, (record.get("first_error") or {}).get("detail", "（未记录）"),
                    args.impact or "（待验证侧补影响功能点/用例/覆盖 bin）", args.case))
    items.append({"path": "impact.md", "sha256": sha256(impact), "size": os.path.getsize(impact)})
    manifest = {
        "schema_version": 1,
        "package_id": fid,
        "kind": "v2d-feedback",
        "created": datetime.datetime.now().isoformat(timespec="seconds"),
        "case": record,
        "items": items,
    }
    with open(os.path.join(out, "MANIFEST.yaml"), "w", encoding="utf-8") as fh:
        yaml.safe_dump(manifest, fh, allow_unicode=True, sort_keys=False)
    with open(os.path.join(out, "CHECKSUMS.sha256"), "w", encoding="utf-8") as fh:
        fh.write("\n".join("%s  %s" % (item["sha256"], item["path"]) for item in items) + "\n")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
