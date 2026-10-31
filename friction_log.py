"""
记录真实成交摩擦（跟研究报告a_share_lab的建议对应）：信号价、用的是市价单还是限价单重试、
失败次数、实际成交均价（买入能从broker持仓接口拿到真实costPrice；卖出这个API拿不到精确成交价，
用限价单价格或决策价做近似，note里注明）。只记本地，不进git——这是真实账户的交易细节。
"""
import csv
import os
import datetime
from contextlib import contextmanager

try:
    import fcntl
except ImportError:  # Windows fallback; see trade_logger.py for rationale.
    fcntl = None
    import msvcrt

_DIR = os.path.dirname(os.path.abspath(__file__))
FRICTION_LOG = os.path.join(_DIR, 'friction_log.local.csv')

_HEADER = ['time', 'account', 'action', 'code', 'name', 'decision_price', 'order_type',
           'limit_price', 'fail_count_before', 'result', 'actual_fill_price', 'slippage', 'note']


@contextmanager
def _exclusive_file_lock(handle):
    if fcntl is not None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        return

    handle.seek(0)
    msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
    try:
        yield
    finally:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def record_friction(account, action, code, name, decision_price, order_type, limit_price,
                     fail_count_before, result, actual_fill_price=None, note=''):
    """记一行真实摩擦数据。action: 'buy'/'sell'；order_type: 'market'/'limit'；
    result: 'success'/'failed'。actual_fill_price为None时slippage留空，不瞎算。"""
    try:
        now = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        slippage = ''
        if actual_fill_price is not None and decision_price:
            slippage = round(actual_fill_price - decision_price, 4)
        row = [now, account, action, code, name, decision_price, order_type,
               limit_price or '', fail_count_before, result, actual_fill_price or '', slippage, note]

        with open(FRICTION_LOG, 'a+', newline='', encoding='utf-8') as f:
            with _exclusive_file_lock(f):
                f.seek(0, os.SEEK_END)
                is_empty = f.tell() == 0
                writer = csv.writer(f)
                if is_empty:
                    writer.writerow(_HEADER)
                writer.writerow(row)
                f.flush()
    except OSError as e:
        print(f'⚠️ 写摩擦日志失败（不影响交易本身）: {e}')
