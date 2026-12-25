import unittest
import numpy as np
import pandas as pd
from strategy_v3 import calculate_signal, signal_at, run_backtest

def sample(n=330):
    rng=np.random.default_rng(7)
    close=10+np.cumsum(rng.normal(.003,.07,n))
    close=np.maximum(close,2)
    return pd.DataFrame({"date":pd.date_range("2024-01-01",periods=n,freq="B"),
      "open":close*.999,"high":close*1.02,"low":close*.98,"close":close,
      "volume":np.full(n,1_000_000.),"amount":close*1_000_000,
      "turnover":np.full(n,.015)})

class StrategyV3Tests(unittest.TestCase):
    def test_scored_signal_and_risk_checks(self):
        s=calculate_signal(sample(),"TEST","测试")
        self.assertGreaterEqual(s["score"],0); self.assertLessEqual(s["score"],100)
        self.assertIn("two_r_room",s["checks"])
        self.assertIn("two_r_target",s)
        self.assertLessEqual(s["scores"]["risk"],10)

    def test_rejects_short_history(self):
        with self.assertRaises(ValueError): calculate_signal(sample(100))

    def test_rejects_missing_columns(self):
        with self.assertRaises(ValueError): calculate_signal(pd.DataFrame({"date":["2025-01-01"]}))

    def test_no_future_rows(self):
        d=sample()
        before=signal_at(d,280)
        extended=pd.concat([d,sample(30).assign(date=lambda x:x.date+pd.Timedelta(days=1000))],ignore_index=True)
        self.assertEqual(before[:2],signal_at(extended,280)[:2])

    def test_backtest_returns_realistic_account_metrics(self):
        r=run_backtest(sample())
        self.assertEqual(r["initial_cash"],100000)
        self.assertGreaterEqual(r["max_drawdown"],-1)
        self.assertIn("trades",r)
        self.assertIn("equity_curve",r)

if __name__=="__main__": unittest.main()
