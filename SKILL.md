---
name: battery-longcycle
description: 读取 Neware .nda 长循环数据，计算比容量/库伦效率/电流密度，并用 headless MATLAB 输出 300 dpi TIF、可编辑 FIG 与可复跑脚本。
---

# 电池长循环自动处理（MATLAB）

## 适用范围

- 输入：Neware `.nda`（BTS 7/8/9）；本轮实测版本 8、29、130。
- 输出：`<stem>.tif`（300 dpi）、`<stem>.fig`（可编辑）、`<stem>_run.m`（可复跑），以及 canonical CSV/JSON 审计文件。
- 默认 `<stem>` 为 `<NDA 原名>-<电流密度>-<活性质量>mg`；单倍率用 `j`，多倍率用 `minj-maxj`，数值 `%.3g`、单位 ASCII `Ag-1`、空格替换为 `-`。`--name` 可显式覆盖。
- 第一后端固定为 MATLAB；Origin 仅有同签名 stub，本轮不实现。
- 不适用于 `.ndax`、`.mpr`、非 Neware 文件或缺少有效活性质量的数据。

## 固定科学口径

1. 活性质量：显式 `--mass-mg` > NDA metadata 的正 `active_mass_mg` > 报错停止；内嵌质量为 0 按缺失处理。
2. 容量：每个工步取最后有效累积值；同圈同方向工步的端点值再求和。禁止把工步内逐行累积量求和。
3. 比容量：充/放电容量均除以同一活性质量，`mAh / g`。
4. 库伦效率：`CE = 100 × Q_discharge / Q_charge`；首圈照算；100%–200% 保留；`CE = 200%` 边界仍算完整。
5. 充电不完整：`Q_charge <= 0`（`zero_charge`）或 `Q_charge < 0.5 × Q_discharge`（`charge_below_half_discharge`，即严格 `CE > 200%`）时，CE 记 NaN 并断线，放电比容量照常保留。理由：CE>200% 物理上只能说明充电工步被截断，不是真实库伦效率。逐圈原因写入审计；不完整圈超过总圈数 10% 时只告警、不阻断。
6. 不完整末圈：末圈完整则保留，不完整则整圈剔除；轴范围、倍率分段、统计量和 CSV 按剔除后集合重算。只有一圈且不完整时明确报错。
7. 循环号：保留 raw cycle；未裁剪时显示统一为 1 基，裁剪后默认从 0 重编号；跳圈插 NaN 断线；raw 回退、重复成圈明确失败。先放后充默认允许并写入审计；严格要求时传 `--require-charge-first`。
8. 电流密度：非 rest 工步 `median(|I_mA|)/1000/m_g`；多倍率按连续循环分段标注，识别不了则失败。
9. CE>110 提醒：CE>110 的圈用深红 `#C00000` 实心点覆盖，曲线仍蓝、不断线；右轴遇到 CE>120 照常扩界，不截断。

## 工作流

### Step 0 — 确认输入

```powershell
$env:PYTHONPATH='<venv>\Lib\site-packages'
& '<你的解释器路径>/python.exe' `
  battery_cycle.py cell.nda --mass-mg 5.0 --outdir figures
```

- 必须使用裸装 Python；venv Python 启动 MATLAB 会触发 `CreateFile failed: 拒绝访问`。
- CLI 先读 `MATLAB_BIN`，再查 PATH 中的 `matlab`；都没有时传 `--matlab-bin "<MATLAB 安装路径>/bin/matlab.exe"`。
- 任一输出已存在且未传 `--force`，整次运行在渲染前停止。

### Step 1 — 解析与规范化

- `nda_io.py` 锁定 `fastnda==1.3.1`，调用底层 `fastnda.nda.read_nda()` 保留独立充/放电累积量。
- `cycle_metrics.py` 生成工步表与循环表；不完整末圈在绘图前剔除并记录审计；所有异常在写图前失败。

### Step 2 — MATLAB headless 渲染

- `matlab -batch`，`figure('Visible','off')`。
- Arial 22 pt；主线 2 pt；轴线/框 2 pt；刻度向外；主/次刻度 7.2/2.88 pt。
- 画布 2972×1410 px；容量红 `#F5736E`、CE 蓝 `#5F73FF`，均空心圆；右轴 spine/tick/label/title 蓝色。
- 左轴 `Specific capacity (mAh g⁻¹)`，0 起；右轴 `Coulombic efficiency (%)`，0–120 起、超出自动扩界；X 轴 `Cycle number` 按实际圈数取整。刻度用 1/2/5 自适应，主刻度区间尽量 4–6；X 轴强制整数圈号标签并禁用指数记法。
- 所有文字统一 22 pt（用户确认值），包括电流密度标注；优先坐标区内左下，沿底边右移。倍率按相对差 ≤2% 单链聚类，代表值取组内中位数；完整列表放不下时，坐标区顶边下移 60 px 后使用顶部页边，仍不缩字号，并写 `annotation_fallback=true` 与实际宽高比。底部坐标区外是最后手段，必须位于 xlabel 下方 ≥20 px、距画布底部 ≥40 px；空间不足明确失败，不静默处理。
- 默认只画放电比容量；充放电两条保留为显式 `--capacity-series both`。
- 全部圈默认绘制；`--cycle-range A:B` 按原始 1-based 圈号裁剪，默认把裁剪起点重编号为 0，后续依次 0,1,2,…；`--keep-original-cycle-numbers` 可保留原号。审计同时写 `cycle_range_requested`、`cycle_range_applied`、`cycle_renumber` 与 `cycle_number_map`（orig_cycle → display_cycle）。倍率分段、CE/容量统计和轴范围均在裁剪后重算；请求越界明确失败。

### Step 3 — 自检后发布

- 曲线点数与 canonical 表一致。
- FIG 含放电与 CE 两条目标曲线（`both` 模式三条）且无 legend。
- TIF 读回 DPI 必须为 300×300，尺寸必须匹配页面。
- 标注不得越界或压住数据点；导出 TIF 后将标注包围盒外膨胀 6 px 统计饱和红/蓝像素，>50 px 即换位或失败；同时要求到最近彩色墨迹 ≥20 px、到坐标区顶脊 ≥20 px、到画布顶边 ≥40 px。
- X 刻度标签强制水平、`Exponent=0`，文本必须与整数主刻度逐一相等。
- TIF 底部必须存在唯一独立的 `Cycle number` 文本带（宽 500–650 px、高 60–100 px、中心对齐绘图区）；整条底部带只允许一个文本块，出现轴指数或第二个文本块即失败，与其它文本带间距 ≥20 px。
- 左/右轴标题分别检查墨迹包围盒与画布安全边距；右轴标题报告最右墨迹列。
- X 主刻度步长按 Arial 字宽/绘图区宽度自适应；相邻标签墨迹间隙必须 ≥8 px。
- FIG 所有文本字号必须为 22 pt；TIF 中 X 刻度数字墨迹高度须在 55–80 px（约 66 px）。
- 放电容量中位数低于记录量化步长 10 倍时，写「容量处于量化下限，疑似空圈/坏电池」告警；只提示，不改数据、不裁点。
- 全部通过后才从临时目录发布到目标目录。

### Step 4 — 交付并询问用户

交付 TIF、FIG、可复跑 `.m` 与 canonical 审计表。出图后必须询问用户是否满意，不能自行宣称最终验收通过。

## 批量模式

```bash
python battery_cycle.py /path/to/ec --batch --outdir /path/to/figures --mass-mg 0.58
```

按「采集 ID + 样品描述前缀」分组，组内保留圈数最多者，同圈数取时间戳最新；单份失败跳过继续。输出目录镜像输入日期目录，并生成 `batch_summary.json` 与 `batch_summary.md`，列出每组保留文件、理由、重复跳过和失败原因。

## 输出命名

默认 `<NDA 原名>-<电流密度>-<活性质量>mg`，单倍率用 `j`，多倍率用 `minj-maxj`；`--name` 可覆盖：

- `<stem>.tif`
- `<stem>.fig`
- `<stem>_run.m`
- `<stem>_canonical_cycles.csv`
- `<stem>_canonical_steps.csv`
- `<stem>_spec.json`

## 已知坑

- `fastnda.read()` 会合并充/放电容量；本技能故意改用底层 `read_nda()`，并在渲染前检查重复 index、乱序/跳号和截断。
- 版本 29 的零日期记录在 Polars 2.x 下会让 fastnda 直接报错；适配层使用安全日期兼容层并写入审计。
- cycle_count 全空时按工步方向重建循环，并在审计注明来源。
- 版本 8 只存净容量，适配层按符号拆成充/放电；真实文件需与 BTSDA 核对。
- 版本 130 metadata 的活性质量可能为 0 或读取位置不可靠；必须用真实样本核对。
- 容量是工步内累积量，不能逐行求和。
- 多倍率分段容差固定 5%，图上只标聚类后的倍率值，区间保留在审计。
- MATLAB 不应直接读取 Polars；Python 输出后端无关 JSON spec。

## 数据安全

- 默认拒绝覆盖任何目标文件。
- 临时目录生成、校验后发布；发布失败恢复旧文件或删除本轮新文件。
- 不修改输入 `.nda`，不修改用户已有 FIG/TIF。

## 验证

```bash
python -m unittest discover -s tests -t . -v
```

开发自测不替代独立验收。
