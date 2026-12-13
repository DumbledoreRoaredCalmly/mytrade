import copy
import datetime as dt
import unittest

from mytrade import blocks as B
from mytrade import config, main
from mytrade.notion import ReadOnlyViolation
from mytrade.portfolio import build_holdings
from mytrade.records import Trade, value

from .fake import current_page, trade

NOW = dt.datetime(2026, 12, 13, 21, 0, tzinfo=config.KST)
# 2026-10-30 종가: 결과를 사용자의 '계산 확인' 값과 대조
OCT30 = {"005930": 225000, "069500": 90670, "360750": 25310}


def price_of(ticker, category):
    return OCT30[ticker]


def run(f, prices=price_of, now=NOW):
    main.run(f, prices, now)


def holdings_rows(f):
    ds = next(d for d, s in f.sources.items() if "평가단가" in s["properties"])
    return {value(p["properties"]["티커"]): {n: value(v) for n, v in p["properties"].items()}
            for p in (f.pages[i] for i in f.sources[ds]["rows"]) if not p["in_trash"]}


def records(f):
    return copy.deepcopy([f.pages[i] for ds in ("dsD", "dsT") for i in f.sources[ds]["rows"]])


def t(side, qty, price, date="2026-10-01"):
    return Trade(date, date, "A", "000001", side, qty, price, "국내종목")


class Rules(unittest.TestCase):
    def test_weighted_average_and_sell(self):
        h, = build_holdings([t("매수", 1, 100), t("매수", 3, 200, "2026-10-02"),
                             t("매도", 2, 999, "2026-10-03")])
        self.assertEqual((h.qty, h.avg), (2, 175))

    def test_sold_out_removed_then_rebuy_resets_average(self):
        sold = [t("매수", 2, 100), t("매도", 2, 150, "2026-10-02")]
        self.assertEqual(build_holdings(sold), [])
        h, = build_holdings(sold + [t("매수", 1, 300, "2026-10-03")])
        self.assertEqual((h.qty, h.avg), (1, 300))

    def test_oversell_rejected(self):
        with self.assertRaises(ValueError):
            build_holdings([t("매수", 1, 100), t("매도", 2, 100, "2026-10-02")])


class Sync(unittest.TestCase):
    def test_first_run(self):
        f = current_page()
        before = records(f)
        run(f)
        self.assertEqual(records(f), before)
        rows = holdings_rows(f)
        self.assertEqual((rows["005930"]["보유수량"], rows["005930"]["매입가"]), (2, 250500))
        self.assertEqual(sum(r["평가금액"] for r in rows.values()), 884440)
        self.assertEqual(sum(r["수익"] for r in rows.values()), -92700)
        out = f.render()
        print("\n" + out)
        self.assertIn("-9.49%", out.splitlines()[1])
        self.assertLess(out.index("계산 확인"), out.index("📊 보유주식"))
        self.assertLess(out.index("📊 보유주식"), out.index("[DB]"))
        props = next(s for s in f.sources.values() if "평가단가" in s["properties"])["properties"]
        self.assertEqual(set(props), {"종목이름", "티커", "평가금액", "수익", "수익률",
                                      "보유수량", "매입가", "평가단가", "분류"})

    def test_second_run_updates_only_timestamp(self):
        f = current_page()
        run(f)
        f.log.clear()
        run(f, now=NOW + dt.timedelta(hours=1))
        self.assertEqual(len(f.log), 1)
        self.assertIn("22:00 KST", f.render().splitlines()[0])

    def test_sell_out_and_new_diary_keep_tables(self):
        f = current_page()
        run(f)
        tables = [i for i, b in f.blocks.items() if b["type"] == "table"
                  and i in f.kids[config.PAGE_ID.replace("-", "")]]
        d3 = f.add_row("dsD", {"제목": "매매일기 (2026-12-01)", "날짜": "2026-12-01"})
        f.add_block(d3, B.block("paragraph", [B.text("12월 일기 본문")]))
        trade(f, d3, "2026-12-01", "KODEX 200", "069500", "매도", 2, 100000, "국내ETF")
        run(f, now=NOW + dt.timedelta(days=1))
        self.assertNotIn("069500", holdings_rows(f))
        out = f.render()
        self.assertIn("12월 일기 본문", out)
        self.assertNotIn("11월 일기 본문", out)
        self.assertNotIn("계산 확인", out)
        self.assertNotIn("KODEX 200 | 069500 | 181", out)
        self.assertIn("2026년 12월 14일 21:00 KST", out)
        # 매매일지 표(8열)와 보유주식 표(9열)는 같은 블록이 유지된다
        keep = [i for i in tables if i in f.blocks and f.blocks[i]["table"]["table_width"] >= 8]
        self.assertEqual(len(keep), 2)
        self.assertLess(out.index("12월 일기 본문"), out.index("📊 보유주식"))
        # 계산 확인이 있는 일기가 다시 최신이 되어도 순서가 유지된다
        f.pages[d3]["in_trash"] = True
        run(f)
        out = f.render()
        self.assertLess(out.index("계산 확인"), out.index("📊 보유주식"))

    def test_price_failure_keeps_previous_or_aborts(self):
        def broken(ticker, category):
            raise LookupError(ticker)

        f = current_page()
        with self.assertRaises(LookupError):
            run(f, broken)
        self.assertEqual(f.log, [])  # 같은 시각이면 직전 가격 유지로 바뀌는 것이 없다
        run(f)
        f.log.clear()
        run(f, broken)
        self.assertEqual(f.log, [])  # 같은 시각이면 직전 가격 유지로 바뀌는 것이 없다

    def test_guard_blocks_record_writes(self):
        f = current_page()
        run(f)
        rid = f.sources["dsT"]["rows"][0]
        for method, path, body in [
                ("PATCH", f"/pages/{rid}", {"in_trash": True}),
                ("PATCH", "/data_sources/dsT", {"properties": {}}),
                ("DELETE", f"/blocks/{config.TRADE_DB_ID}", None),
                ("POST", "/pages", {"parent": {"data_source_id": "dsT"}})]:
            with self.assertRaises(ReadOnlyViolation):
                f.request(method, path, body)


if __name__ == "__main__":
    unittest.main()
