import csv
from concurrent.futures import ThreadPoolExecutor

import friction_log
import trade_logger


def test_trade_logger_writes_with_platform_lock(tmp_path, monkeypatch):
    path = tmp_path / "strategy_log.local.md"
    monkeypatch.setattr(trade_logger, "STRATEGY_LOG", str(path))

    trade_logger.record_trade("模拟盘", "buy", "600000", "浦发银行", 100, 10.0)

    content = path.read_text(encoding="utf-8")
    assert "| 模拟盘 | 买入 | 600000 浦发银行 | 100 | 10.00 |" in content


def test_friction_logger_writes_with_platform_lock(tmp_path, monkeypatch):
    path = tmp_path / "friction_log.local.csv"
    monkeypatch.setattr(friction_log, "FRICTION_LOG", str(path))

    friction_log.record_friction(
        "模拟盘", "buy", "600000", "浦发银行", 10.0, "market", None, 0, "success"
    )

    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["code"] == "600000"
    assert rows[0]["result"] == "success"


def test_concurrent_friction_records_keep_one_header_and_every_row(tmp_path, monkeypatch):
    path = tmp_path / 'friction_log.local.csv'
    monkeypatch.setattr(friction_log, 'FRICTION_LOG', str(path))
    def write_row(number):
        friction_log.record_friction('paper', 'buy', str(number), '', 10, 'market', None, 0, 'success')
    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(write_row, range(16)))
    with path.open(encoding='utf-8', newline='') as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 16
    assert {row['code'] for row in rows} == {str(number) for number in range(16)}
