import unittest
import numpy as np
import pandas as pd
from strategy_v3_rsi import signal_at_rsi, run_backtest_rsi

def sample(n=330):
    rng=np.random.default_rng(17)
    close=10+np.cumsum(rng.normal(.002,.08,n))
    close=np.maximum(close,2)
    return pd.DataFrame({"date":pd.date_range("2024-01-01",periods=n,freq="B"),
      "open":close*.999,"high":close*1.02,"low":close*.98,"close":close,
      "volume":np.full(n,1_000_000.),"amount":close*1_000_000,"turnover":np.full(n,.015)})

class StrategyV30RSITests(unittest.TestCase):
    def test_backtest_metrics(self):
        result=run_backtest_rsi(sample())
        self.assertEqual(result["strategy"],"v30_rsi")
        self.assertEqual(result["initial_cash"],100000)
        self.assertGreaterEqual(result["max_drawdown"],-1)

    def test_no_future_rows(self):
        d=sample()
        first=signal_at_rsi(d,280)
        extended=pd.concat([d,sample(30).assign(date=lambda x:x.date+pd.Timedelta(days=1000))],ignore_index=True)
        self.assertEqual(first[:2],signal_at_rsi(extended,280)[:2])

    def test_rejects_insufficient_history(self):
        buy,exit_sig,_=signal_at_rsi(sample(100),99)
        self.assertFalse(buy); self.assertFalse(exit_sig)

if __name__=="__main__": unittest.main()
