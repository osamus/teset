import unittest
import pandas as pd
import numpy as np
from strategy_bollinger_rsi6 import indicators, backtest

class BollingerRSI6Tests(unittest.TestCase):
    def test_rsi6_column_and_bollinger(self):
        x=np.linspace(10,15,80)+np.sin(np.arange(80))*0.2
        d=pd.DataFrame({"date":pd.date_range("2024-01-01",periods=80),
          "open":x,"high":x*1.02,"low":x*.98,"close":x,"volume":100000})
        z=indicators(d)
        self.assertIn("rsi6",z.columns)
        self.assertIn("percent_b",z.columns)
        self.assertTrue(z.rsi6.dropna().between(0,100).all())
    def test_backtest_returns_metrics(self):
        x=np.linspace(10,12,100)+np.sin(np.arange(100))*0.3
        d=pd.DataFrame({"date":pd.date_range("2024-01-01",periods=100),
          "open":x,"high":x*1.03,"low":x*.97,"close":x,"volume":100000})
        r=backtest(d)
        self.assertEqual(r["bars"],100)
        self.assertIn("max_drawdown",r)
if __name__=="__main__": unittest.main()
