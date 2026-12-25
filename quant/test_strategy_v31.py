import unittest
from unittest.mock import patch
import numpy as np
import pandas as pd
from strategy_v31 import indicators, signal_at, run_backtest

def sample(n=330):
    rng=np.random.default_rng(123)
    close=10+np.cumsum(rng.normal(0.002,0.07,n))
    close=np.maximum(close,2)
    return pd.DataFrame({"date":pd.date_range("2024-01-01",periods=n,freq="B"),
      "open":close*0.999,"high":close*1.02,"low":close*0.98,
      "close":close,"volume":np.full(n,1_000_000.0)})

class V31Tests(unittest.TestCase):  # Regression coverage for baseline stop behavior
    def test_indicator_columns(self):
        d=indicators(sample())
        for c in ("percent_b","rsi14","atr14","price_rank","volume_ratio"): self.assertIn(c,d)
    def test_no_future_rows(self):
        d=indicators(sample())
        a=signal_at(d,270,"v31")
        d2=indicators(pd.concat([sample(),sample(30).assign(date=lambda x:x.date+pd.Timedelta(days=1000))],ignore_index=True))
        self.assertEqual(a[0:2],signal_at(d2,270,"v31")[0:2])
    def test_backtest_costs_and_t1(self):
        result=run_backtest(sample(),"bollinger_original")
        self.assertEqual(result["initial_cash"],100000)
        self.assertGreaterEqual(result["max_drawdown"],-1)
        self.assertIn("trades",result)
    def test_original_bollinger_baseline_has_no_added_atr_stop(self):
        frame=sample()
        frame.loc[252,"low"]=1.0
        def fake_signal(d,i,strategy):
            return (True,False,"test entry") if i==250 else (False,False,"")
        with patch("strategy_v31.signal_at", side_effect=fake_signal):
            result=run_backtest(frame,"bollinger_original")
        self.assertGreater(result["open_shares"],0)

    def test_requires_250_bars(self):
        with self.assertRaises(ValueError): indicators(sample(100))

if __name__=="__main__": unittest.main()
