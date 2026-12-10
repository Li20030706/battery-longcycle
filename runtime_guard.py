# -*- coding: utf-8 -*-
"""运行环境保护：venv Python 启动 MATLAB 会触发 CreateFile 拒绝访问。"""
from __future__ import annotations

import sys


def ensure_bare_python(script: str) -> None:
    if sys.prefix == sys.base_prefix:
        return
    raise RuntimeError(
        "检测到 venv Python。MATLAB 子进程必须由裸装 Python 启动。\n"
        "请使用裸装 Python 3.11，并把当前 venv 的 Lib\\site-packages 加入 PYTHONPATH，例如：\n"
        "  $env:PYTHONPATH='<venv>\\Lib\\site-packages'\n"
        "  & '<你的解释器路径>/python.exe' '%s'\n"
        "依赖仍由 venv 管理，但运行入口使用裸装解释器。" % script
    )
