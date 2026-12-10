# Examples

端到端示例使用 fastnda 上游公开 fixture（通过 `BATTERY_FIXTURES_DIR` 指向），不是用户真实数据。

- `nda8/`：NDA 版本 8，净容量符号拆分路径。
- `nda29/`：NDA 版本 29，独立充/放电容量路径；fixture 先放后充，示例显式使用 `--allow-discharge-first`。
- `nda130/`：NDA 版本 130 / BTS9.1，独立充/放电容量路径，多倍率分段；示例显式使用 5000 mg 活性质量，得到约 0.6/0.24 A g⁻¹ 的示范倍率。

示例输出均经过 TIF 300 dpi、尺寸、FIG 曲线点数、无图例和标注避让自检。
