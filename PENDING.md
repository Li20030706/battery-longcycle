# PENDING：真实数据已到，仍需用户拍板

2026-12-09 已用 `_user_data/ec` 的 212 个真实 `.nda` 做诊断，并完成三张端到端图。以下项目已有工程默认，但最终口径仍需用户确认。

## PENDING-01 运行解释器

- 当前默认：CLI 检测到 venv 立即报错，要求裸装 Python 3.11 + `PYTHONPATH=<venv>\Lib\site-packages`。
- 已确认：venv Python 直接 spawn MATLAB 稳定触发 `CreateFile failed: 拒绝访问`；裸装 Python 正常。
- 用户确认后改：若希望彻底免环境变量，可改用 MATLAB 独立服务/批处理服务，或把 Python 依赖装进裸装解释器。

## PENDING-02 版本 29 零日期兼容

- 当前默认：fastnda 1.3.1 + Polars 2.x 遇到 `Y/M/D=0` 会把日期清洗为安全值后继续，审计写入 `date_parser=fastnda_polars_safe_datetime`。
- 已确认：`Cusa 5A_...-7-3-...nda` 原始报错 `Invalid date components (0,0,0)`；兼容后暴露重复 index。
- 用户确认后改：若零日期代表异常导出，应在 `nda_io.py::_safe_nda_datetime` 改为拒绝；若时间字段不参与绘图，可保留当前降级。

## PENDING-03 先放后充

- 当前默认：允许先放后充，循环表写 `first_step_discharge=true`，文件审计写 `first_step_discharge=true`。
- 已确认：`20261117-1` 的 147 圈全部先放后充；`CuSA 5A` 的 60,500 圈也先放后充。
- 严格模式：`--require-charge-first`。
- 用户确认后改：若先放后充代表 formation，需要在图或审计中增加 initial-cycle 标记；改 `cycle_metrics.py::_validate_active_sequence`。

## PENDING-04 多倍率分段标注

- 当前默认：相邻循环电流密度中位数相对差 ≤5% 归为一段；图上将排序倍率按相对差 ≤2% 单链聚类，以组内中位数 `%.3g` 展示，详细区间在 canonical/spec 审计。
- 已确认：`20261117-1` 得到 8 段、7 个聚类值：0.2 / 0.5 / 0.8 / 1 / 2 / 2.5 / 3 A g⁻¹；`20261020` 的 36 段聚成 8 组。
- 标注落位：坐标区内优先；完整聚类列表放不下时，坐标区顶边下移 60 px 后使用顶部页边，写 `annotation_fallback=true` 与实际宽高比。底部坐标区外必须位于 xlabel 下方 ≥20 px、距底部 ≥40 px，空间不足明确失败，并写 `annotation_degraded=true`。导出 TIF 后按膨胀 6 px 的红/蓝像素与 20/40 px 最小间距再查碰撞。
- 用户确认后改：若要在图上直接显示 cycles a-b，需调整 `battery_cycle_draw.m` 的 `current_text` 布局；改 `cycle_metrics.py::_segment_currents` 可调整 5% 容差。

## PENDING-05 真实 cycle 字段与重建

- 当前默认：优先 raw cycle；0 基转 1 基；raw 回退/重复成圈报错。cycle_count 全空时按工步方向重建，并写 `cycle_source=reconstructed_from_steps`。
- 已确认：当前诊断的 `CuSA 5A` cycle 字段完整（1–60500）；`Cusa 5A` 在日期兼容后因重复 index 被拦截。
- 用户确认后改：若真实文件出现 cycle 全空，需要用户确认重建后是否与 BTSDA Cycle Index 一致；改 `nda_io.py::_reconstruct_cycles`。

## PENDING-06 分段残片

- 当前默认：没有完整充放电圈、CE 全 NaN 时报 `NDA:FragmentFile`；显式 `--allow-fragment` 才出图。
- 已确认：`2026.6.11\1-8 ...2818576734.nda` 只有 1 圈、2303 行、Rest+CC_Chg，无放电，默认拒绝。
- 用户确认后改：若希望自动合并同批次按时间排序的残片，需要单独实现合并模块与覆盖/冲突策略。

## PENDING-07 不完整末圈

- 当前默认：末圈不完整时保留容量、CE 留 NaN，并写 `incomplete_last_cycle=true`。
- 已确认：2124 圈长循环文件与 28,749 圈 3A 文件末圈均不完整。
- 用户确认后改：若末圈也不要，改 `cycle_metrics.py::build_cycle_tables` 的末圈策略。

## PENDING-08 异常大 CE / 轴刻度

- 当前默认：100%–200% 保留；严格 >200% 判充电不完整并断 CE；右轴至少 0–120%，真实 CE 超出时自动扩界。
- 已确认：2124 圈文件首圈原 CE=8081.70%，现为 NaN；右轴回落到 0–120%。异常容量点仍全部保留。
- 用户确认后改：若希望固定 0–120% 并裁剪/标注离群点，或使用 log 轴，改 `battery_core.py::make_plot_spec`。

## PENDING-09 重复 index / 乱序

- 当前默认：渲染前报 `NDA:DuplicateIndex` / `NDA:IndexOrder`；重复且跳号时同时报两个码。
- 已确认：验收合成文件 `duplicate_index.nda` 与 `out_of_order.nda` 内容序列相同，均为 `[1,1,3,4,5,6,7]`，因此错误信息会同时包含两个码。
- 用户确认后改：若真实文件允许 index 跳号，需要明确哪些跳号合法；改 `nda_io.py::load_nda` 的 index 校验。

## PENDING-10 活性质量

- 当前默认：显式 `--mass-mg` > NDA metadata 正 `active_mass_mg` > 报错。
- 已确认：三张示例分别使用内嵌 0.7 mg、1.0 mg、0.76 mg；部分 2026.6.12 文件内嵌质量为 0。
- 用户确认后改：若文件名中的 mA 实际是电流而非电流密度，或质量需要人工录入，请提供批次质量表；改 `battery_cycle.py::_resolve_mass`。

## PENDING-11 MATLAB 工程文件含义

- 当前默认：`.fig + .m + .tif`，不做 `.prj`；`.m` 读取同目录 `_spec.json`。
- 用户确认后改：若需要 `.prj`，增加 MATLAB Project 打包步骤。

## PENDING-12 用户手绘参考图样式（已锁定）

- 当前默认：画布 2972×1410 px；容量红 `#F5736E`、CE 蓝 `#5F73FF`；两条曲线均空心圆；右轴 spine/tick/label/title 蓝色；无图例。
- 轴标题：`Specific capacity (mAh g⁻¹)` / `Coulombic efficiency (%)` / `Cycle number`。
- 刻度：1/2/5 自适应，主刻度区间尽量 4–6；左轴 0 起，右轴至少 0–120；X 按实际圈数取整。
- 电流密度：优先坐标区内左下，沿底边右移；坐标区外必须避开 xlabel 并保留 20/40 px 间距，空间不足明确失败。
- 绘图区：宽高比 2.16:1，右边界保留约 1.5 in，避免右轴标题裁切；主/次刻度按 300 dpi 实测校准到约 30/12 px。
- 用户确认后改：颜色/标记/字号若还有调整，改 `battery_core.py` 与 `battery_cycle_draw.m`。

## PENDING-13 是否画充电容量（用户已确认）

- 当前默认：只画放电比容量；充放电两条保留为显式 `--capacity-series both`。
- 用户原话：只画放电比容量曲线。
- 后续若改回两条，只需切换 CLI 参数与文档。

## PENDING-14 圈数与异常点（用户已确认）

- 当前默认：全部圈绘制，不做截断；异常点全部保留，不做鲁棒裁剪。
- 用户原话：1000 圈只是示例，真实数据全部画；异常点是电池坏掉又恢复的真实工况，正常。
- `--cycle-range 5:1000` 仅用于生成对齐图，不改变全量默认。

## PENDING-15 充电不完整与高 CE 判定（用户已确认）

- 当前默认：`Qc <= 0`（zero_charge）或 `Qc < 0.5×Qd`（charge_below_half_discharge，严格 CE>200%）时 CE=NaN；放电容量保留。
- 边界：CE=200% 仍算完整；首圈不特判；缺反向工步仍按原规则报错。
- 审计：逐圈记录圈号、Qc、Qd、原因；汇总 `low_charge_incomplete_count`、`high_ce_incomplete_count`；不完整圈 >10% 只告警。
- 依据：212 文件扫描中 50/176 份可解析文件出现 CE>200%，因此改用同圈比较，删除旧的全量中位数 10% 判据。
