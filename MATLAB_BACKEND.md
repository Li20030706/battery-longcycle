# MATLAB headless backend

## 调用

```bat
"<MATLAB 安装路径>/bin/matlab.exe" -wait -nosplash -nodesktop -batch "addpath('/path/to/battery-longcycle'); battery_cycle_draw(spec, false)"
```

通常由 `battery_cycle.py` 自动调用，不需要手工运行 MATLAB。

## 渲染契约

- 输入：`battery_core.make_plot_spec()` 生成的 JSON 可序列化 spec；不完整末圈已在渲染前剔除。
- 页面：2972 × 1410 px（9.907 × 4.700 in），300 dpi。
- 字体：Arial 22 pt；所有文字（含电流密度标注）统一 22 pt，为用户确认值。
- 曲线：2 pt 实线 + 空心圆；Discharge 红 `#F5736E`，CE 蓝 `#5F73FF`；Charge 默认浅红空心圆，可 `--capacity-series discharge` 关闭。CE>110 的圈额外覆盖深红 `#C00000` 实心点，不改变蓝色曲线与断线规则。
- 轴：2 pt 框、刻度向外、主/次刻度 7.2/2.88 pt、无图例；右轴整体蓝色。
- 双轴：左 Specific capacity，0 起；右 Coulombic efficiency，0–120% 起；1/2/5 自适应刻度。X 轴强制整数圈号标签并禁用指数记法。
- 电流密度：相邻排序倍率按相对差 ≤2% 单链聚类，代表值取组内中位数并格式化为 `%.3g`；完整聚类值优先坐标区内展示，放不下时使用顶部页边，仍保留 22 pt。顶部 fallback 文件将坐标区顶边下移 60 px，并写 `annotation_fallback=true` 与实际 `axes_aspect_ratio`；常规图保持 2.16:1。
- CE 口径：`Qc <= 0` 或 `Qc < 0.5×Qd`（严格 CE>200%）判充电不完整，CE=NaN；放电容量保留。CE=200% 边界仍完整。逐圈原因与 >10% 告警写入审计。

## 自检

1. 三条曲线点数等于 canonical cycle 行数。
2. FIG 中三条 Tag 曲线存在，且没有 legend；CE>110 标记点数与审计计数一致。
3. 电流密度标注先做几何点碰撞筛选，再在导出 TIF 上将标注包围盒外膨胀 6 px 统计饱和红/蓝像素；>50 px 即判碰撞。另断言标注到最近彩色墨迹 ≥20 px、到坐标区顶脊 ≥20 px、到画布顶边 ≥40 px，不满足则换候选位置，连续失败明确报错。唯一倍率超过 6 个时自动换行；完整聚类列表在坐标区内放不下时，坐标区顶边下移 60 px 后使用顶部页边，仍保留 22 pt，并写 `annotation_fallback=true` 与实际宽高比。底部外部标注必须位于 xlabel 下方、间距 ≥20 px、距画布底部 ≥40 px；空间不足直接失败，不缩字号、不静默处理。
4. TIF `imfinfo` 的 X/Y DPI 均为 300。
5. TIF 像素尺寸等于 `round(page_in × 300)`。
6. X 刻度标签旋转角必须为 0 且模式 manual，`Exponent=0` 且模式 manual，标签文本必须与整数主刻度逐一相等；底部必须存在唯一独立的 `Cycle number` 文本带：宽 500–650 px、高 60–100 px、中心对齐绘图区。整条底部带只允许一个文本块，出现轴指数或第二个文本块即失败；与其它文本带无纵向重叠、间距 ≥20 px。
7. 从 TIF 墨迹包围盒检查相邻 X 主刻度标签，最小间隙必须 ≥8 px；测量带先跳过主刻度长度，并剔除跨绘图区墨迹 >50% 的图框/脊线抗锯齿行。
8. 左/右轴标题分别检查独立墨迹包围盒与画布安全边距；右轴标题另报最右墨迹列，触及画布边缘即失败。
9. FIG 所有文本字号必须为 22 pt；TIF 中 X 刻度数字墨迹高度须在 55–80 px。
10. 临时 FIG reopen 后仍可编辑，最终保存为 `Visible='on'`。
11. 审计记录 xlabel/轴标题包围盒、标注位置与量化下限诊断；放电容量中位数 < 10×记录量化步长时写入「容量处于量化下限，疑似空圈/坏电池」告警，只告警、不改数据。

## 发布

Python 后端在临时目录生成全部文件，完成 DPI/尺寸/存在性校验后才发布。默认拒绝覆盖；`--force` 覆盖时先备份，发布失败恢复。

## 当前边界

- Origin 后端仅有 stub。
- venv Python 直接 spawn MATLAB 会触发 `CreateFile failed: 拒绝访问`；必须使用裸装 Python + `PYTHONPATH` 指向 venv site-packages。CLI 会检测并提示。
- 真实用户 `.nda` 已到位；三张端到端图与剩余拍板项见 `PENDING.md`。
- 可复跑 `.m` 读取同目录 `<stem>_spec.json`，避免大文件 JSON 内嵌为单行 MATLAB 字符常量。
