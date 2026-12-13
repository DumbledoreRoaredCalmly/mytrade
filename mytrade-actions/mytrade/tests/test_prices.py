"""FinanceDataReader를 가짜 모듈로 바꿔 가격 처리만 확인한다."""
import sys
import types
import unittest

import pandas as pd

from mytrade import prices


class Prices(unittest.TestCase):
    def setUp(self):
        data = {"005930": [100.0, 110.0, float("nan")], "AAPL": [200.0], "USD/KRW": [1400.0]}
        fake = types.ModuleType("FinanceDataReader")
        fake.DataReader = lambda s, start: pd.DataFrame({"Close": data.get(s, [])})
        sys.modules["FinanceDataReader"] = fake
        self.addCleanup(sys.modules.pop, "FinanceDataReader")

    def test_latest_valid_close(self):
        self.assertEqual(prices.current_price("005930", "국내종목"), 110)

    def test_overseas_converted(self):
        self.assertEqual(prices.current_price("AAPL", "해외종목"), 280000)

    def test_missing_raises(self):
        with self.assertRaises(LookupError):
            prices.current_price("999999", "국내종목")


if __name__ == "__main__":
    unittest.main()
