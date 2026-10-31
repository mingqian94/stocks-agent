import hashlib
import json

import pandas as pd
import pytest

from a_share_lab.data import validate_cache_coverage


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_rejects_stale_or_tampered_cache(tmp_path):
    members = tmp_path / 'memberships.csv.gz'
    benchmark = tmp_path / 'benchmark_csi800.csv.gz'
    prices = tmp_path / 'prices'
    prices.mkdir()
    pd.DataFrame({'code': ['sh.600000']}).to_csv(members, index=False, compression='gzip')
    benchmark.write_bytes(b'benchmark')
    symbol = prices / 'sh_600000.csv.gz'
    symbol.write_bytes(b'prices')
    pd.DataFrame([{'code': 'sh.600000', 'sha256': _digest(symbol)}]).to_csv(tmp_path / 'manifest.csv', index=False)
    (tmp_path / 'metadata.json').write_text(json.dumps({'start_date': '2021-01-01',
        'end_date': '2026-10-31', 'failed_symbols': [], 'membership_sha256': _digest(members),
        'benchmark_sha256': _digest(benchmark)}), encoding='utf-8')
    validate_cache_coverage(tmp_path, '2025-01-01', '2026-10-31')
    with pytest.raises(ValueError, match='Cache covers'):
        validate_cache_coverage(tmp_path, '2025-01-01', '2026-11-01')
    symbol.write_bytes(b'corrupt')
    with pytest.raises(ValueError, match='hash mismatch'):
        validate_cache_coverage(tmp_path, '2025-01-01', '2026-10-31')
