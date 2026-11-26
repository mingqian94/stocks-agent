# 新增策略首轮验证

> 历史记录：反转策略错误沿用 MA20 趋势退出；该版本结果不能用于判断反转信号，修复后的结果见 library_validation_fixed_2026_10_31。

日期：2026-10-31。两个历史区间独立从现金开始回放；均属于探索数据。

| 策略 | 区间 | 成本 | 累计收益 | 最大回撤 | 对CSI800收益差 | 平仓笔数 |
|---|---|---|---:|---:|---:|---:|
| lib_momentum_lowvol | historical_2021_2024 | base | 18.83% | -20.90% | 41.27% | 697 |
| lib_momentum_lowvol | historical_2021_2024 | high_cost | 13.71% | -22.17% | 36.15% | 697 |
| lib_momentum_lowvol | historical_2025_2026 | base | 1.79% | -7.52% | -4.80% | 350 |
| lib_momentum_lowvol | historical_2025_2026 | high_cost | -0.42% | -8.00% | -7.01% | 350 |
| lib_multihorizon | historical_2021_2024 | base | -60.19% | -68.92% | -37.75% | 816 |
| lib_multihorizon | historical_2021_2024 | high_cost | -63.10% | -70.41% | -40.66% | 818 |
| lib_multihorizon | historical_2025_2026 | base | 25.48% | -26.76% | 18.89% | 377 |
| lib_multihorizon | historical_2025_2026 | high_cost | 21.96% | -27.00% | 15.37% | 377 |
| lib_reversal_lowvol | historical_2021_2024 | base | -86.61% | -88.29% | -64.18% | 8390 |
| lib_reversal_lowvol | historical_2021_2024 | high_cost | -92.14% | -92.68% | -69.71% | 8262 |
| lib_reversal_lowvol | historical_2025_2026 | base | -59.64% | -59.98% | -66.23% | 4182 |
| lib_reversal_lowvol | historical_2025_2026 | high_cost | -69.32% | -69.32% | -75.91% | 4185 |
| lib_trend_quality | historical_2021_2024 | base | -61.65% | -70.28% | -39.21% | 829 |
| lib_trend_quality | historical_2021_2024 | high_cost | -64.26% | -71.61% | -41.83% | 828 |
| lib_trend_quality | historical_2025_2026 | base | 48.36% | -27.07% | 41.77% | 376 |
| lib_trend_quality | historical_2025_2026 | high_cost | 45.82% | -27.46% | 39.23% | 375 |

## 结果筛查

- lib_momentum_lowvol：未满足两区间高成本正收益、正收益差及最大回撤不超过30%的联合粗筛。
- lib_multihorizon：未满足两区间高成本正收益、正收益差及最大回撤不超过30%的联合粗筛。
- lib_reversal_lowvol：未满足两区间高成本正收益、正收益差及最大回撤不超过30%的联合粗筛。
- lib_trend_quality：未满足两区间高成本正收益、正收益差及最大回撤不超过30%的联合粗筛。

## 证据边界

- 首轮只验证新增的四条可运行策略，其他目录中的方向仍待接入。
- 测试通过证明代码约束成立，不证明策略收益有效。
- 基础佣金3bp、滑点5bp；高成本佣金5bp、滑点10bp，另按引擎规则扣税费。
- 使用全历史预热、历史成分股、T+1、下一开盘、成交限制、公司行动及个人分红税。
- 日线撮合、半年股票池、公司行动和CSI800价格指数基准的已有局限继续适用。
- 没有进行参数搜索；当前两个历史区间均不是未见过的样本外。
- 本次结果不授权交易；未接账户或改变交易配置。
