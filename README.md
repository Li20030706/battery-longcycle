# battery-longcycle

Neware `.nda` 长循环自动处理 skill：Python 负责解析与科学计算，MATLAB 负责 headless 双轴渲染。

## 安装

```bash
python -m pip install -r requirements.txt
```

需要 MATLAB R2026a（已实测 Update 5）。CLI 先读 `MATLAB_BIN`，再查 PATH 中的 `matlab`；两者都没有时显式传 `--matlab-bin`：

```powershell
$env:PYTHONPATH='<venv>\Lib\site-packages'
& '<你的解释器路径>/python.exe' `
  battery_cycle.py cell.nda --mass-mg 5.0 `
  --matlab-bin '<MATLAB 安装路径>/bin/matlab.exe' --outdir figures
```

**必须使用裸装 Python 运行入口。** 本机 venv Python 启动 MATLAB 会稳定触发 `CreateFile failed: 拒绝访问`；依赖仍可装在 venv，只需把 venv 的 `Lib\site-packages` 加入 `PYTHONPATH`。CLI 检测到 venv 会立即给出上述提示。

## 输出

- `<stem>.tif`：300 dpi
- `<stem>.fig`：可编辑 MATLAB 图
- `<stem>_run.m`：读取同目录 `<stem>_spec.json` 的可复跑脚本
- `<stem>_canonical_cycles.csv` / `<stem>_canonical_steps.csv`：审计表
- `<stem>_spec.json`：后端无关 PlotSpec

默认文件名为 `<NDA 原名>-<电流密度>-<活性质量>mg`：单倍率使用 `j`，多倍率使用 `minj-maxj`；数值按 `%.3g`，单位写作 ASCII `Ag-1`，空格替换为 `-`。例如 `cell-1Ag-1-0.58mg.tif`、`cell-0.2-3Ag-1-0.7mg.tif`。`--name` 可显式覆盖主干；实际文件名与命名字段写入审计。

默认拒绝覆盖；只有 `--force` 允许覆盖。先放后充默认允许并写入审计；严格要求先充后放时传 `--require-charge-first`。没有完整充放电圈的分段残片默认拒绝，显式 `--allow-fragment` 才放行。

`--cycle-range A:B` 按原始 1-based 圈号裁剪，默认将裁剪起点重编号为 0；`--keep-original-cycle-numbers` 保留原号。审计写请求区间、实际区间、是否重编号及完整 `orig_cycle → display_cycle` 映射。倍率分段、统计量和轴范围均在裁剪后重算，越界请求明确失败。

不完整末圈默认整圈剔除；剔除后圈数、轴范围、倍率分段、统计量和 CSV 同步重算，只有一圈且不完整时明确报错。CE>110 的圈用深红 `#C00000` 实心点提醒，曲线仍蓝、不断线；CE>120 时右轴继续按 20 扩界，不截断。

批量模式使用 `python battery_cycle.py /path/to/ec --batch --outdir figures`：按「采集 ID + 样品描述前缀」分组，保留圈数最多者，同圈数取时间戳最新；单份失败跳过，输出镜像日期目录并生成 `batch_summary.json` / `batch_summary.md`。

样式对齐用户手绘参考图：2972×1410 px、容量红 `#F5736E`、CE 蓝 `#5F73FF`、空心圆、右轴蓝色、无图例、电流密度优先坐标区内左下，倍率按 2% 聚类。所有文字统一 22 pt（用户确认值）。默认只画放电比容量；充放电两条保留为显式 `--capacity-series both`。全部圈默认绘制；`--cycle-range` 用于按原始圈号筛选并默认从 0 重编号。X 主刻度步长按 22 pt 字宽和绘图区宽度自适应，强制整数圈号并禁用指数。发布前将标注框外膨胀 6 px 检查红/蓝曲线像素，并断言 20/40 px 最小间距；同时检查底部整带文本块数、xlabel、左右轴标题与 X 标签间隙。顶部 fallback 文件会下移坐标区并记录实际宽高比；容量长期处于量化下限时只写告警。

## 分层

```text
battery_cycle.py          CLI 入口
  ├─ nda_io.py            fastnda 1.3.1 薄适配层
  ├─ cycle_metrics.py     工步/循环指标与异常校验
  ├─ battery_core.py      PlotSpec、样式、输出安全
  ├─ matlab_backend.py    MATLAB -batch 包装与发布
  │    └─ battery_cycle_draw.m
  ├─ batch_mode.py        批量去重、失败跳过与汇总
  └─ origin_backend.py    同签名 stub（NotImplemented）
```

## 测试

```bash
python -m unittest discover -s tests -t . -v
```

可选集成测试通过环境变量开启；未设置时对应用例跳过：

```bash
export BATTERY_FIXTURES_DIR='/path/to/fastnda/fixtures'
export BATTERY_REAL_DATA_DIR='/path/to/ec'
python -m unittest discover -s tests -t . -v
```

上游 fixture 端到端示例见 `examples/`。真实用户 `.nda` 到位后必须重新做独立验收。
