# 作者：vick
# 邮箱：ykun@yk9811.com

"""数据根。优先环境变量 UVF_ROOT，其次兼容旧 ADF_ROOT，否则为本仓库。"""

import os


def project_root():
    # 数据根环境变量：UVF_ROOT 优先；ADF_ROOT 是更名前的历史兼容名（存量
    # 脚本、CI 与既有测试仍可用）。两个变量都认，UVF_ROOT 优先。
    for key in ("UVF_ROOT", "ADF_ROOT"):
        override = os.environ.get(key, "").strip()
        if override:
            return os.path.abspath(override)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
