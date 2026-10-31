import json
import sqlite3

import pandas as pd
import pytest

from a_share_lab.corporate_action_download import load_complete_actions


def test_corporate_action_loader_refuses_incomplete_coverage(tmp_path):
    pd.DataFrame({'code': ['sh.600000', 'sh.600001']}).to_csv(
        tmp_path / 'memberships.csv.gz', index=False, compression='gzip')
    with sqlite3.connect(tmp_path / 'corporate_actions.sqlite3') as connection:
        connection.execute('CREATE TABLE queries (code TEXT, year INTEGER, payload TEXT, PRIMARY KEY(code, year))')
        connection.execute('INSERT INTO queries VALUES (?, ?, ?)', ('sh.600000', 2025, json.dumps([])))
    with pytest.raises(RuntimeError, match='1/2 queries missing'):
        load_complete_actions(tmp_path, 2025, 2025)


def test_loader_deduplicates_identical_economic_terms_but_keeps_distinct_dividends(tmp_path):
    pd.DataFrame({'code': ['sh.600000']}).to_csv(tmp_path / 'memberships.csv.gz', index=False, compression='gzip')
    base = {'code': 'sh.600000', 'dividRegistDate': '2025-05-01',
            'dividOperateDate': '2025-05-02', 'dividPayDate': '2025-05-02',
            'dividStockMarketDate': '', 'dividStocksPs': '0', 'dividReserveToStockPs': ''}
    records = [{**base, 'dividCashPsBeforeTax': '0.3', 'dividPlanDate': '2025-04-01'},
               {**base, 'dividCashPsBeforeTax': '0.3', 'dividPlanDate': '2025-04-02'},
               {**base, 'dividCashPsBeforeTax': '0.2', 'dividPlanDate': '2025-04-03'}]
    with sqlite3.connect(tmp_path / 'corporate_actions.sqlite3') as connection:
        connection.execute('CREATE TABLE queries (code TEXT, year INTEGER, payload TEXT, PRIMARY KEY(code, year))')
        connection.execute('INSERT INTO queries VALUES (?, ?, ?)', ('sh.600000', 2025, json.dumps(records)))
    actions = load_complete_actions(tmp_path, 2025, 2025)
    assert sorted(actions.dividCashPsBeforeTax.tolist()) == [0.2, 0.3]
