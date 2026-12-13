"""FinanceDataReader(pip 패키지명: finance-datareader)로 최신 가격 조회."""
from datetime import timedelta

from . import config

OVERSEAS = {"해외종목", "해외ETF"}  # USD 종목으로 보고 원화 환산 (단가는 원화로 기록)


def latest_close(symbol: str) -> float:
    import FinanceDataReader as fdr  # 테스트는 설치 없이 돌 수 있도록 여기서 불러온다

    start = (config.now_kst() - timedelta(days=14)).strftime("%Y-%m-%d")  # 연휴 대비 2주
    closes = fdr.DataReader(symbol, start)["Close"].dropna()
    if closes.empty:
        raise LookupError(f"{symbol}: 최근 2주 가격이 없습니다")
    return float(closes.iloc[-1])


def current_price(ticker: str, category: str) -> float:
    """1주당 최신 가격(원). 실패하면 LookupError."""
    try:
        price = latest_close(ticker)
        if category in OVERSEAS:
            price *= latest_close("USD/KRW")
        if not price > 0:
            raise ValueError(f"잘못된 가격: {price}")
    except Exception as e:
        raise LookupError(f"{ticker} 현재가 조회 실패: {e!r}") from e
    return price
