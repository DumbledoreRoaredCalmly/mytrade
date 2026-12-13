import unittest
from unittest import mock

from mytrade import chart, publish
from mytrade.portfolio import Holding

from .fake import current_page
from .test_sync import NOW, price_of
from mytrade import main

HELD = [Holding("삼성전자", "005930", "국내종목", 2, 250500, 179500),
        Holding("KODEX 200", "069500", "국내ETF", 2, 111520, 78885),
        Holding("TIGER 미국S&P500", "360750", "국내ETF-해외", 10, 25310, 23095)]


class Chart(unittest.TestCase):
    def test_category_totals(self):
        data = chart.by_category(HELD)
        self.assertEqual([(n, v) for n, v, _ in data],
                         [("국내종목", 359000), ("국내ETF", 157770), ("국내ETF-해외", 230950)])
        self.assertAlmostEqual(sum(p for *_, p in data), 100)

    def test_png_is_deterministic(self):
        png = chart.render(HELD)
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertEqual(png, chart.render(HELD))
        self.assertTrue(chart.render([]).startswith(b"\x89PNG"))

    def test_page_image_added_once_then_updated(self):
        f = current_page()
        main.run(f, price_of, NOW, upload=lambda png: "https://example.com/chart.png?v=1")
        out = f.render()
        self.assertLess(out.index("📊 보유주식"), out.index("🥧 분류별 비율"))
        self.assertLess(out.index("🥧 분류별 비율"), out.index("[DB]"))
        main.run(f, price_of, NOW, upload=lambda png: "https://example.com/chart.png?v=2")
        out = f.render()
        self.assertEqual(out.count("[이미지]"), 1)
        self.assertIn("v=2", out)

    def test_publish_commits_only_on_change(self):
        store, calls = {}, []

        def api(token, method, url, body=None):
            calls.append(method)
            if method == "PUT":
                import base64, hashlib
                raw = base64.b64decode(body["content"])
                store["f"] = {"sha": hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest(),
                              "download_url": "https://raw/chart.png"}
                return {"content": store["f"]}
            return store.get("f")

        with mock.patch.object(publish, "_api", api):
            first = publish.publish("t", "u/mychart", b"one")
            self.assertEqual(publish.publish("t", "u/mychart", b"one"), first)
            self.assertNotEqual(publish.publish("t", "u/mychart", b"two"), first)
        self.assertEqual(calls.count("PUT"), 2)


if __name__ == "__main__":
    unittest.main()
