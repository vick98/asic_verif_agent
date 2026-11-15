# 作者：vick
# 邮箱：ykun@yk9811.com

"""验证实例产物文件的唯一列表。docs、numeric、marks 与 trace 都从这里取。

`input/` 下只认 `<sys>_input.md`，其余是交付包副本与机器清单，闸门不按文档检查。
`evidence/` 与 `signoff/` 里的 Markdown 是受闸门的产物；`report/` 是工作底稿，不进闸门。
"""

import os

DOC_FOLDERS = ("input", "vplan_doc", "env_doc", "cov_doc", "debug_doc",
               "regress_doc", "evidence", "signoff")
# {sys}_verif_signoff.md 不在跳过之列：它由引擎渲染，但仍要进 docs 闸门
# 查章节与占位（见下方 folder == "signoff" 分支）。
SKIP_SUFFIX = ("_status.md", "_decision.md")


def sys_name_of(sys_root):
    return os.path.basename(os.path.abspath(sys_root).rstrip(os.sep))


def doc_paths(sys_root):
    """返回 {相对路径: 绝对路径}，只含要进闸门的 Markdown 产物。"""
    name = sys_name_of(sys_root)
    overview = "input/%s_input.md" % name
    found = {}
    for folder in DOC_FOLDERS:
        base = os.path.join(sys_root, folder)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, files in os.walk(base):
            dirnames[:] = sorted(item for item in dirnames if item != "__pycache__")
            for fn in sorted(files):
                if not fn.endswith(".md") or fn.endswith(SKIP_SUFFIX):
                    continue
                rel = os.path.relpath(os.path.join(dirpath, fn), sys_root).replace(os.sep, "/")
                if folder == "input" and rel != overview:
                    continue
                if folder == "signoff" and rel.endswith("_verif_signoff.md"):
                    # 签核记录由引擎渲染；仍进 docs 闸门检查章节与占位。
                    pass
                found[rel] = os.path.join(dirpath, fn)
    return found


def doc_texts(sys_root):
    """返回 {相对路径: 正文}。"""
    out = {}
    for rel, path in doc_paths(sys_root).items():
        with open(path, encoding="utf-8", errors="replace") as fh:
            out[rel] = fh.read()
    return out
