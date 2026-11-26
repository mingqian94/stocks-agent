"""Fixed exploratory library validation; no parameter selection or trading."""
from dataclasses import asdict
from pathlib import Path
import argparse
import json
import hashlib
import subprocess
import pandas as pd

from .corporate_action_download import load_complete_actions
from .data import default_cache_dir, load_public_bundle, validate_cache_coverage
from .engine import BacktestConfig, run_backtest
from .experiments import _flat_result, _annual_rows
from .research_library import library_specs, prepare_library_features


def fingerprints(cache):
    root = Path(__file__).resolve().parents[1]
    paths = sorted(cache.glob('prices/*.csv.gz')) + [
        cache / 'memberships.csv.gz', cache / 'benchmark_csi800.csv.gz',
        cache / 'corporate_actions.sqlite3', root / 'research/corporate_action_overrides.csv']
    paths += sorted((root / 'a_share_lab').glob('*.py'))
    result = {}
    for path in paths:
        if path.exists():
            h = hashlib.sha256()
            with path.open('rb') as f:
                for block in iter(lambda: f.read(1024 * 1024), b''):
                    h.update(block)
            result[str(path.relative_to(root))] = h.hexdigest()
    return result


def write_report(out: Path):
    summary = pd.read_csv(out / 'summary.csv')
    if len(summary) != 16:
        raise ValueError('Expected all 16 experiment results before reporting')
    lines = ['# 新增策略首轮验证', '',
             '日期：2026-10-31。两个历史区间独立从现金开始回放；均属于探索数据。', '',
             '| 策略 | 区间 | 成本 | 累计收益 | 最大回撤 | 对CSI800收益差 | 平仓笔数 |',
             '|---|---|---|---:|---:|---:|---:|']
    for r in summary.itertuples():
        lines.append(f'| {r.strategy} | {r.split} | {r.cost_case} | '
                     f'{r.total_return:.2%} | {r.max_drawdown:.2%} | '
                     f'{r.excess_total_return:.2%} | {r.trades} |')
    lines += ['', '## 结果筛查', '']
    for name, group in summary.groupby('strategy', sort=False):
        high = group[group.cost_case == 'high_cost']
        if (high.total_return > 0).all() and (high.excess_total_return > 0).all() and (high.max_drawdown >= -.30).all():
            verdict = '满足本次粗筛，可进一步滚动验证；尚未通过策略验收'
        else:
            verdict = '未满足两区间高成本正收益、正收益差及最大回撤不超过30%的联合粗筛'
        lines.append(f'- {name}：{verdict}。')
    lines += ['', '## 证据边界', '',
              '- 首轮只验证新增的四条可运行策略，其他目录中的方向仍待接入。',
              '- 测试通过证明代码约束成立，不证明策略收益有效。',
              '- 基础佣金3bp、滑点5bp；高成本佣金5bp、滑点10bp，另按引擎规则扣税费。',
              '- 使用全历史预热、历史成分股、T+1、下一开盘、成交限制、公司行动及个人分红税。',
              '- 日线撮合、半年股票池、公司行动和CSI800价格指数基准的已有局限继续适用。',
              '- 没有进行参数搜索；当前两个历史区间均不是未见过的样本外。',
              '- 本次结果不授权交易；未接账户或改变交易配置。']
    (out / 'REPORT.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    out = args.output_dir
    out.mkdir(parents=True, exist_ok=False)
    cache = default_cache_dir()
    validate_cache_coverage(cache, '2021-01-01', '2026-10-31')
    actions = load_complete_actions(cache, 2021, 2026)
    bundle = load_public_bundle(cache)
    print('Preparing full-history features', flush=True)
    prepared = prepare_library_features(bundle.prices)
    specs = library_specs()
    (out / 'protocol.json').write_text(json.dumps({
        'origin': 'exploratory_after_observing_history_not_frozen_out_of_sample',
        'specs': [asdict(s) for s in specs],
        'data_last_date': str(bundle.prices.date.max()),
        'git_head': subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, check=True).stdout.strip(),
        'file_sha256': fingerprints(cache),
        'cost_configs': {'base': asdict(BacktestConfig(personal_dividend_tax=True)),
                         'high_cost': asdict(BacktestConfig(personal_dividend_tax=True, commission_rate=.0005, slippage_bps=10))},
        'limitations': ['daily bar execution proxy', 'semiannual membership snapshots',
                        'CSI800 price index benchmark', 'no real forward trading evidence'],
    }, ensure_ascii=False, indent=2), encoding='utf-8')
    records, annual = [], []
    for spec in specs:
        for split, start, end in [('historical_2021_2024', '2021-01-01', '2024-12-31'),
                                  ('historical_2025_2026', '2025-01-01', '2026-10-31')]:
            for cost, config in [
                ('base', BacktestConfig(personal_dividend_tax=True)),
                ('high_cost', BacktestConfig(personal_dividend_tax=True,
                                             commission_rate=.0005, slippage_bps=10)),
            ]:
                print(f'{spec.name} {split} {cost}', flush=True)
                result = run_backtest(prepared, bundle.memberships, bundle.benchmark,
                                      spec, start, end, config, corporate_actions=actions)
                record = _flat_result(result, split)
                record['cost_case'] = cost
                records.append(record)
                annual.extend(dict(row, cost_case=cost) for row in _annual_rows(result, split))
                prefix = f'{spec.name}_{split}_{cost}'
                for key in ('equity_curve', 'trades', 'open_positions'):
                    if isinstance(result.get(key), pd.DataFrame):
                        result[key].to_csv(out / f'{prefix}_{key}.csv', index=False)
                pd.DataFrame(records).to_csv(out / 'summary.csv', index=False)
                pd.DataFrame(annual).to_csv(out / 'annual.csv', index=False)
    write_report(out)
    print('Validation complete', flush=True)


if __name__ == '__main__':
    main()
