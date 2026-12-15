"""한 번 실행하면 Notion 페이지를 DB 내용과 일치시킨다."""
import logging
import os
import sys

from . import analysis, chart, config, holdings_db, page, prices, publish
from .notion import Notion
from .portfolio import build_holdings
from .records import latest_diary, parse_trade

log = logging.getLogger("mytrade")


def run(api: Notion, price_of=prices.current_price, now=None, upload=None,
        close_on=None) -> None:
    now = now or config.now_kst()
    api.protect(config.DIARY_DB_ID, config.TRADE_DB_ID)

    # 1) 읽기: 여기서 실패하면 아무것도 쓰지 않는다
    diary_ds = api.data_source_id(config.DIARY_DB_ID)
    trade_ds = api.data_source_id(config.TRADE_DB_ID)
    diary_rows = api.query(diary_ds)
    trade_rows = api.query(trade_ds)
    api.protect(diary_ds, trade_ds, *(r["id"] for r in diary_rows + trade_rows))

    parsed = [(r, parse_trade(r)) for r in trade_rows]
    holdings = build_holdings([t for _, t in parsed if t])
    diary = latest_diary(diary_rows)

    database_id = holdings_db.find(api.children(config.PAGE_ID))
    old_rows = []
    if database_id:
        old_rows = api.query(api.data_source_id(database_id))
    fallback = holdings_db.previous_prices(old_rows)
    for h in holdings:
        try:
            h.price = price_of(h.ticker, h.category)
        except LookupError as e:
            if h.ticker not in fallback:
                raise
            h.price = fallback[h.ticker]
            log.warning("%s -> 직전 평가단가 유지", e)

    # 2) 쓰기
    before = api.writes
    ds = holdings_db.ensure(api, database_id)
    holdings_db.sync_rows(api, ds, old_rows, holdings)
    if diary:
        linked = [t for r, t in parsed if t and diary.id in
                  [x["id"] for x in r["properties"]["매매일기"]["relation"]]]
        linked.sort(key=lambda t: (t.date, t.created, t.side == "매도", t.category != "국내종목"))
        page.sync_diary(api, diary, linked)
    page.sync_holdings(api, holdings)
    page.sync_summary(api, holdings, now)
    if upload:  # upload(png[, 경로]) -> 이미지 주소
        page.sync_chart(api, upload(chart.render(holdings)))
    if close_on:  # close_on(티커, 날짜) -> 종가
        analysis.sync(api, holdings, [t for _, t in parsed if t], price_of, close_on, upload)
    log.info("%s KST 동기화 완료: 보유 %d종목, 변경 %d건",
             f"{now:%Y-%m-%d %H:%M}", len(holdings), api.writes - before)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    token = os.getenv("NOTION_TOKEN")
    if not token:
        log.error("NOTION_TOKEN 환경변수가 없습니다.")
        return 2
    upload = None
    chart_token = os.getenv("MYCHART_TOKEN")
    if chart_token:
        repo = os.getenv("MYCHART_REPO") or f"{os.getenv('GITHUB_REPOSITORY_OWNER', '')}/mychart"
        upload = lambda png, path=publish.PATH: publish.publish(chart_token, repo, png, path)
    else:
        log.warning("MYCHART_TOKEN이 없어 차트는 건너뜁니다.")
    try:
        run(Notion(token), upload=upload, close_on=analysis.close_on)
    except Exception as e:
        log.error("동기화 실패: %s", e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
