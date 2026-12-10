# -*- coding: utf-8 -*-
"""Origin 后端接缝；本轮只声明接口，不实现。"""


def render(spec: dict, outdir: str, force: bool = False, matlab_bin: str | None = None) -> list[str]:
    """输入后端无关 PlotSpec，输出发布后的文件路径列表。"""
    raise NotImplementedError(
        "Origin 后端尚未实现。接缝：输入 battery_core.make_plot_spec() 生成的 PlotSpec，"
        "输出与 MATLAB 后端同签名的路径列表；本轮只实现 MATLAB。"
    )
