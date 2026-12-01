# A 股公开数据策略实验室

当前策略及验证状态汇总：[2026-12-01 策略现状](../research/策略现状_2026-12-01.md)。

策略与特征积累入口见 [研究目录](RESEARCH_CATALOG.md)。新增四条 `lib_` 探索策略可通过 `quick_backtest` 运行；外部框架、财务及ETF方向的待接入条件也在目录中逐项记录。

单项动量、低波与组合的探索性对照入口：`python -m a_share_lab.factor_ablation --output-dir research/results/factor_ablation_NEW`。结果需结合同规则下的成本和年度表现解释。

每周买入检查实验：`python -m a_share_lab.weekly_entry_experiment --output-dir research/results/weekly_entry_NEW`。卖出和止损仍每日检查；不是每周全组合调仓。

MA20退出缓冲实验：`python -m a_share_lab.ma20_buffer_experiment --output-dir research/results/ma20_buffer_NEW`。对照原规则、连续两次跌破和跌破2%，保持止损不变。

固定止盈实验：`python -m a_share_lab.take_profit_experiment --output-dir research/results/take_profit_NEW`。对照无固定止盈、15%和20%，止损、MA20及持有期不变。

批量验证新增四条策略（两个历史区间×基础/高成本，共16组）：

```powershell
python -m a_share_lab.library_validation --output-dir research/results/library_validation_NEW
```

输出目录必须尚不存在，防止覆盖已完成的实验。入口验证缓存覆盖及公司行动，使用个人分红税；高成本为佣金5bp、单边滑点10bp。输出协议、累计收益/回撤汇总、逐年收益、每日权益和交易明细。所有历史区间都标为探索，不能作为冻结样本外或真实前向成绩。

这个目录用于公开、可重复的日线研究，不读取真实账户、密钥或券商 API，也不会向模拟盘/实盘下单。

增量更新入口：`python -m a_share_lab.incremental_update --target data/a_share_lab_20261130 --end 2026-11-30 --workers 3`。目标目录必须与原缓存不同，且先有覆盖目标日期的新成员快照；程序复用原始价格，补充新增行情并刷新2026年公司行动。运行失败可依据回执重试；仍须检查活跃成员覆盖、公司行动与参考价异常。当前入口用于2026年数据，不能原样用于其他年份。

数据来源、接口、当前快照规模以及“Git 中包含/不包含什么”的完整说明见仓库根目录 [`README.md`](../README.md)。核心行情来自 BaoStock 0.9.3；原始逐股票日线只保存在被 Git 忽略的本地缓存中。

## 快速运行

```powershell
python -m pip install -r requirements-research.txt
python -m a_share_lab.experiments --download
python -m a_share_lab.horizons
python -m a_share_lab.sequoia_x
python -m pytest -q tests/test_a_share_lab.py
```

日常验证单个既有策略时，不要重跑全量实验：

```powershell
python -m a_share_lab.quick_backtest --strategy risk_adjusted20_4_ma20 `
  --start 2025-01-01 --end 2026-10-31
```

它验证本地缓存和公司行动覆盖，按与正式回测相同的完整预热历史、分红税和公司行动口径回放一条策略；默认只打印结果，不会下载数据或写文件。

## 冻结前向观察审计

`forward_audit` 只重放两条在 2026-08 前冻结的策略：
`daily_breakout_2_fixed` 和 `risk_adjusted20_4_ma20`。它不会筛选新参数，也不读取
账户、密钥或订单流水。结果是基于公开日线和代理成交的研究证据，不能替代模拟盘或券商成交记录。

```powershell
# 首次下载使用独立缓存目录；不要用 --refresh 覆盖已有快照。
python -m a_share_lab.experiments --download --end 2026-10-31 `
  --cache-dir data/a_share_lab_new --output-dir research/results/new_snapshot
# 单独下载全部股票、年份的公司行动后才能运行一致的扣税审计。
python -m a_share_lab.corporate_action_download --cache-dir data/a_share_lab_new
python -m a_share_lab.forward_audit --start 2026-08-01 --end 2026-10-31 `
  --cache-dir data/a_share_lab_new
```

审计会写出 `research/results/forward_current/a_share_forward_audit.csv` 和同名 JSON，并固定检查：
至少 63 个交易日、最大回撤不低于 -30%、扣费后跑赢 CSI800、以及高成本情景收益为正。
任何条件不通过都只表示继续观察或淘汰，绝不构成自动交易授权。

这是事后公开日线重放，不是当时实际运行的前向模拟记录。当前入口会使用完整公司行动和个人分红税口径，结果默认写到 `research/results/forward_current/`；根目录下较早的审计文件仅保留作历史对照。

## 可选 Kronos 信号（低资源模式）

Kronos 仅产生收盘后横截面分数，实际成交仍由本目录的 A 股撮合引擎处理。
模型、tokenizer、官方源码提交、随机种子和采样参数均固定；默认使用 CPU、1 线程、
官方配对 `Kronos-mini + Kronos-Tokenizer-2k`、batch 1、sample 1。模型权重和预测缓存不会写入 Git；加载器会拒绝已知的非官方模型/tokenizer 配对。

```powershell
python -m pip install -r requirements-kronos.txt
python -m a_share_lab.kronos_setup
python -m a_share_lab.kronos_experiment `
  --codes sh.600000 `
  --start 2026-07-01 --end 2026-07-31 `
  --max-signal-dates 1
```

本机工程冒烟可以使用少量股票和日期；完整 CSI800 多年滚动推理应转移到内存和
算力更充足的机器。少量股票的 pilot 回测只能验证信号、缓存和撮合链路，不构成
收益有效性证据。

首次运行会从 BaoStock 下载历史沪深 300 + 中证 500 成分股快照和日线，缓存到已被 `.gitignore` 排除的 `data/a_share_lab/`。单股票文件支持断点续传；再次执行同一命令会复用缓存。小型汇总结果写到 `research/results/`。

默认协议：

- 研究区间：2021-01-01 至 2026-07-31；
- 训练/研究：2021-01-01 至 2024-12-31；
- 样本外：2025-01-01 至 2026-07-31；
- 股票池：历史日期可获得的沪深 300 + 中证 500 半年度快照；
- 信号：收盘后计算，下一交易日开盘尝试成交；
- 撮合：不复权 OHLC，停牌和一字板不假定成交；
- 连续信号：使用点时 `pctChg` 累乘，避免把除权缺口当成收益；
- 约束：普通 A 股 T+1、主板 100 股单位、科创板最低 200 股；
- 成本：可配置佣金、最低佣金、分时代印花税、过户费和滑点；
- 同一日 K 同时触及止损止盈时，保守地先按止损处理。

## 研究边界

### 公司行动试验性修正

回测引擎可通过 `run_backtest(..., corporate_actions=...)` 接收 BaoStock 分红明细。
模型按登记日收盘持股记录权益，按除权日调整止损参考价、派息日入账税前现金、
送转股上市日增加可卖股份；送转股未上市期间保守地阻止该持仓整体卖出。
现金分红采用税前金额，未模拟个人持股期限相关税、碎股、配股及其他公司行动；
这不是券商级账务模拟。默认传 `None` 保留旧回测行为。

`corporate_action_replay` 使用的明细只覆盖旧版回测持仓且参考价变化超过 0.5% 的
候选事件，策略路径改变后会出现未覆盖事件。其输出仅用于工程和敏感性探索，
不能据此判断收益、比较策略或称为完整修正。必须先补全股票池全期间的公司行动、
核对失败和日期覆盖，再做独立验证与正式重跑。

这是日线代理实验，不能冒充当前 `stock_auto_trade.py` 的盘中 3 分钟扫描回测。它回答的是：“如果只用每天收盘后可知的数据，下一开盘执行，这类动量/反转假设是否仍有净收益？”

开盘买入价在涨停或开盘卖出价在跌停时，保守地判为不成交；不会因为日内开板而事后假定按开盘价成交。开盘时未触及价格限制并不保证实际成交，日线仍看不到集合竞价排队与流动性。分级市场仓位使用上一交易日的收盘与均线。中证800对照为价格指数，并非股息再投资的总收益指数；每日等权对照仅用于研究，未包含换仓成本。

第一版仍有明确限制：

- 指数成分使用半年度点时快照，不是每日全市场可交易列表；
- OHLCV 看不到盘口排队，普通触板成交只能近似；
- `pctChg` 连续序列不是精确分红再投资组合；
- 默认佣金假设是全包佣金，若改成逐项费率必须避免重复扣证管费/经手费；
- 没有分钟数据，无法复刻盘中排名变化与实际买入时点。

规则、数据风险和策略假设的一手来源见 [`research/a_share_strategy_research.md`](../research/a_share_strategy_research.md)。

首轮完整结论见 [`research/a_share_backtest_report_2026-08-02.md`](../research/a_share_backtest_report_2026-08-02.md)。报告明确区分冻结样本外与看过测试集后的二代探索；当前没有策略通过真实自动交易验收。
