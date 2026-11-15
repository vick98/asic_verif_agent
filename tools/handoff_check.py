#!/usr/bin/env python3
# 作者：vick
# 邮箱：ykun@yk9811.com

"""交付包自检：schema/逐文件 sha256/kind/级别/包内无外部路径/CHECKSUMS 校验。

与 framework/gates/handoff.py 同口径：item 缺 sha256 记失败；item 与 package
路径按 realpath 断言包内（拦中段 ..）；包内软链文件与软链目录都拒绝；
CHECKSUMS.sha256 存在时逐行校验。
"""

import argparse
import hashlib
import os
import sys

import yaml

LEVEL_ORDER = {"plan": 0, "rtl": 1, "signoff": 2}


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _inside(root, path):
    """path（realpath 解析软链与 .. 后）是否落在 root 目录内。"""
    root_real = os.path.realpath(root)
    path_real = os.path.realpath(path)
    return path_real == root_real or path_real.startswith(root_real + os.sep)


def check_checksums(pkg_dir):
    """包内 CHECKSUMS.sha256 存在时逐行校验（格式 "digest␣␣path"）。"""
    errors = []
    path = os.path.join(pkg_dir, "CHECKSUMS.sha256")
    if not os.path.isfile(path):
        return errors
    with open(path, encoding="utf-8", errors="replace") as fh:
        for lineno, line in enumerate(fh, 1):
            text = line.strip()
            if not text or text.startswith("#"):
                continue
            digest, sep, rel_path = text.partition("  ")
            digest = digest.strip()
            rel_path = rel_path.strip()
            if not sep or not rel_path:
                errors.append("CHECKSUMS 第 %d 行格式应为“digest␣␣path”：%s" % (lineno, text[:60]))
                continue
            target = os.path.join(pkg_dir, rel_path)
            if not os.path.isfile(target):
                errors.append("CHECKSUMS 列出的文件不存在：%s" % rel_path)
                continue
            actual = sha256(target)
            if actual != digest.lower():
                errors.append("CHECKSUMS 不一致：%s" % rel_path)
    return errors


def check(pkg_dir):
    errors = []
    manifest_path = os.path.join(pkg_dir, "MANIFEST.yaml")
    if not os.path.isfile(manifest_path):
        return ["缺 MANIFEST.yaml：%s" % pkg_dir]
    try:
        with open(manifest_path, encoding="utf-8") as fh:
            manifest = yaml.safe_load(fh) or {}
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        return ["MANIFEST.yaml 解析失败：%s" % exc]
    if manifest.get("schema_version") != 1:
        errors.append("schema_version 应为 1")
    level = str(manifest.get("level") or "")
    if level not in LEVEL_ORDER:
        errors.append("level 非法：%r" % level)
    for key in ("package_id", "source", "items"):
        if not manifest.get(key):
            errors.append("缺 %s" % key)
    items = manifest.get("items") or []
    covered = set()
    for item in items:
        rel = str(item.get("path") or "")
        if not rel:
            errors.append("item 缺 path")
            continue
        if os.path.isabs(rel) or rel.startswith(".."):
            errors.append("item 路径必须是包内相对路径：%s" % rel)
        elif not _inside(pkg_dir, os.path.join(pkg_dir, rel)):
            errors.append("item 路径越出包目录（含中段 ..）：%s" % rel)
        path = os.path.join(pkg_dir, rel)
        covered.add(os.path.normpath(path))
        if not os.path.isfile(path):
            errors.append("缺文件：%s" % rel)
            continue
        expected = str(item.get("sha256") or "")
        actual = sha256(path)
        if not expected:
            errors.append("item 缺 sha256 字段：%s" % rel)
        elif expected != actual:
            errors.append("sha256 不一致：%s" % rel)
        if not item.get("kind"):
            errors.append("item 缺 kind：%s" % rel)
    for dirpath, dirnames, files in os.walk(pkg_dir):
        for fn in files:
            path = os.path.normpath(os.path.join(dirpath, fn))
            if os.path.islink(path):
                errors.append("包内不允许软链文件：%s" % os.path.relpath(path, pkg_dir))
            if path in covered:
                continue
            if fn in ("MANIFEST.yaml", "CHECKSUMS.sha256", "README.md", "CONVENTIONS.md"):
                continue
            errors.append("包内文件未登记：%s" % os.path.relpath(path, pkg_dir))
        for name in dirnames:
            if os.path.islink(os.path.join(dirpath, name)):
                errors.append("包内不允许软链目录：%s" % name)
    errors.extend(check_checksums(pkg_dir))
    required = {int(x) for x in manifest.get("required_for") or []}
    if required and level:
        # 级别覆盖的最低停点：plan 覆盖 1–10，rtl 覆盖 12/13，signoff 覆盖 15/16
        if level == "plan" and any(sid >= 12 for sid in required):
            errors.append("plan 级包的 required_for 不应包含 12 及以上")
        if level == "rtl" and any(sid >= 15 for sid in required):
            errors.append("rtl 级包的 required_for 不应包含 15 及以上")
    return errors


def main(argv=None):
    parser = argparse.ArgumentParser(description="交付包自检")
    parser.add_argument("package")
    args = parser.parse_args(argv)
    package = os.path.abspath(args.package)
    if not os.path.isdir(package):
        print("包目录不存在：%s" % package, file=sys.stderr)
        return 1
    errors = check(package)
    if errors:
        for item in errors:
            print("失败 %s" % item)
        print("结论：失败（%d 项）" % len(errors))
        return 1
    print("结论：通过（%s）" % os.path.basename(package))
    return 0


if __name__ == "__main__":
    sys.exit(main())
