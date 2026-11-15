# 作者：vick
# 邮箱：ykun@yk9811.com

"""local_verif 的 EDA 驱动占位：工具不可用，框架不会调用这里的脚本拼装。"""


def lint_script(*args, **kwargs):
    raise RuntimeError("local_verif 剖面未提供 lint 能力")


def coverage_script(*args, **kwargs):
    raise RuntimeError("local_verif 剖面未提供覆盖率能力")


def parse(capability, log, note=""):
    return {}
