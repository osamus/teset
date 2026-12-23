import unittest
import numpy as np
import pandas as pd
from strategy_v3 import calculate_signal


def sample_frame(n=300):
    rng = np.random.default_rng(7)
    # 合成缓慢上行后回撤企稳的数据，仅用于接口/边界测试，不代表真实行情
    close = 10 + np.cumsum(rng.normal(0.005, 0.08, n))
    close = np.maximum(close, 1)
    return pd.DataFrame({
        "date": pd.date_range("2024-01-01", periods=n, freq="B"),
        "open": close * 0.998, "high": close * 1.015,
        "low": close * 0.985, "close": close,
        "volume": np.full(n, 1_000_000.0),
        "amount": close * 1_000_000,
        "turnover": np.full(n, 1.5),
    })


class StrategyV3Tests(unittest.TestCase):
    def test_returns_scored_signal(self):
        result = calculate_signal(sample_frame(), "TEST", "测试")
        self.assertIn("score", result)
        self.assertGreaterEqual(result["score"], 0)
        self.assertLessEqual(result["score"], 100)
        self.assertIn("checks", result)
        self.assertIn("initial_stop", result)

    def test_rejects_short_history(self):
        with self.assertRaises(ValueError):
            calculate_signal(sample_frame(100))

    def test_rejects_missing_columns(self):
        with self.assertRaises(ValueError):
            calculate_signal(pd.DataFrame({"date": ["2025-01-01"]}))


if __name__ == "__main__":
    unittest.main()
