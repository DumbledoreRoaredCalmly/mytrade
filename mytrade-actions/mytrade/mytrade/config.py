"""설정값. ID는 환경변수로 덮어쓸 수 있고, 토큰은 반드시 환경변수(Secret)로만 받는다."""
import os
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9), "KST")

PAGE_ID = os.getenv("NOTION_PAGE_ID", "435da63e-65c9-8189-8783-c819b73c2c82")
DIARY_DB_ID = os.getenv("NOTION_DIARY_DB_ID", "435da63e-65c9-81b2-ba53-e16045723974")
TRADE_DB_ID = os.getenv("NOTION_TRADE_DB_ID", "435da63e-65c9-8196-a3b5-cd6095813213")

HOLDINGS_DB_TITLE = "보유주식"
HOLDINGS_HEADING = "📊 보유주식"
CHART_HEADING = "🥧 분류별 비율"
MORE_URL = ("https://app.notion.com/p/435da63e65c981b2ba53e16045723974"
            "?v=435da63e65c9810abab9000c6c9b4220")


def now_kst() -> datetime:
    return datetime.now(KST)
