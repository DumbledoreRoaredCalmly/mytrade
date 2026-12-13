"""나의 추가 분석: ① 삼성전자 쏠림(ETF 속 삼성전자 포함) ② 개별종목 손절 기준 점검."""
import logging
from datetime import date, timedelta

from . import blocks as B
from . import config, page
from .notion import Notion
from .portfolio import Holding
from .records import Trade

log = logging.getLogger("mytrade")

HEADING = "🔍 나의 추가 분석"

# ① 쏠림: 편입 비중은 자동 조회가 아니라 고정값이다. 가끔 새 값으로 바꾼다.
SAMSUNG = "005930"
ETF_SAMSUNG_WEIGHT = {"069500": 0.3434}  # KODEX 200 (삼성자산운용 발표, 2026-11-18)
WEIGHT_DATE = "2026-11-18"
LIMIT = 0.30  # 실질 비중이 30%를 넘으면 경고

# ② 손절: 개별종목만 점검하고 지수 ETF는 제외. (비교 ETF 티커, 분류, 이름)
BENCHMARK = {"국내종목": ("069500", "국내ETF", "KODEX 200"),
             "해외종목": ("360750", "국내ETF-해외", "TIGER 미국S&P500")}
WATCH, CUT = -0.05, -0.10  # 지수 대비


def close_on(symbol: str, day: str) -> float:
    """day(YYYY-MM-DD) 또는 그 직전 거래일의 종가."""
    import FinanceDataReader as fdr

    end = date.fromisoformat(day)
    closes = fdr.DataReader(symbol, (end - timedelta(days=14)).isoformat(), day)["Close"].dropna()
    if closes.empty:
        raise LookupError(f"{symbol}: {day} 무렵의 가격이 없습니다")
    return float(closes.iloc[-1])


def samsung_exposure(holdings: list[Holding]) -> tuple[float, float, float]:
    """(직접 보유액, ETF 속 삼성전자 금액, 전체 평가금액)"""
    direct = sum(h.value for h in holdings if h.ticker == SAMSUNG)
    inside = sum(h.value * ETF_SAMSUNG_WEIGHT.get(h.ticker, 0) for h in holdings)
    return direct, inside, sum(h.value for h in holdings)


def benchmark_rate(trades: list[Trade], ticker: str, bench: str, now_price: float,
                   close) -> float:
    """같은 날 같은 돈으로 비교 ETF를 샀다면 지금 수익률이 얼마인지."""
    qty = cost = units = 0.0
    mine = [t for t in trades if t.ticker == ticker]
    for t in sorted(mine, key=lambda t: (t.date, t.created, t.side == "매도")):
        if t.side == "매수":
            qty += t.qty
            cost += t.qty * t.price
            units += t.qty * t.price / close(bench, t.date)
        else:
            keep = max(0.0, 1 - t.qty / qty)
            qty, cost, units = qty * keep, cost * keep, units * keep
    return units * now_price / cost - 1


def verdict(gap: float) -> str:
    if gap <= CUT:
        return "🚨 손절 검토"
    if gap <= WATCH:
        return "👀 주의"
    return "✅ 유지"


def stop_loss_rows(holdings, trades, price_of, close) -> list:
    rows = [["종목이름", "내 수익률", "비교 대상", "비교 수익률", "차이", "판단"]]
    rows = [[[B.text(c)] for c in rows[0]]]
    for h in holdings:
        if h.category not in BENCHMARK:
            continue
        bench, category, label = BENCHMARK[h.category]
        try:
            other = benchmark_rate(trades, h.ticker, bench, price_of(bench, category), close)
        except Exception as e:  # 비교 가격을 못 구해도 나머지 갱신은 계속한다
            log.warning("%s 손절 점검 실패: %s", h.name, e)
            rows.append([[B.text(h.name)], [B.signed(page.signed_pct(h.rate))], [B.text(label)],
                         [B.text("-")], [B.text("-")], [B.text("가격 조회 실패")]])
            continue
        gap = h.rate - other
        rows.append([[B.text(h.name)], [B.signed(page.signed_pct(h.rate))], [B.text(label)],
                     [B.signed(page.signed_pct(other))], [B.signed(f"{gap * 100:+.2f}%p")],
                     [B.text(verdict(gap))]])
    return rows


def build(holdings, trades, price_of, close) -> list:
    """[(블록 종류, 내용)] — page.reconcile 형식."""
    direct, inside, total = samsung_exposure(holdings)
    share = lambda v: f"{v / total * 100:.1f}%" if total else "0.0%"
    table = [["구분", "금액", "전체 중 비중"],
             ["직접 보유", page.won(direct), share(direct)],
             ["KODEX 200 안의 삼성전자", page.won(inside), share(inside)],
             ["합계(실질 비중)", page.won(direct + inside), share(direct + inside)]]
    over = total and (direct + inside) / total > LIMIT
    message = (f"⚠️ 삼성전자 실질 비중 {share(direct + inside)} — 기준 {LIMIT:.0%}를 넘었습니다. "
               "추가 매수는 다른 자산 위주로 검토하세요." if over else
               f"✅ 삼성전자 실질 비중 {share(direct + inside)} — 기준 {LIMIT:.0%} 이내입니다.")

    rows = stop_loss_rows(holdings, trades, price_of, close)
    note = (f"기준: 비교 대상보다 {abs(WATCH):.0%}p 이상 낮으면 주의, {abs(CUT):.0%}p 이상 낮으면 "
            "손절 검토. 비교 대상은 같은 날 같은 금액을 샀다고 가정합니다. 지수 ETF는 점검에서 제외합니다.")
    return [
        ("heading_3", [B.text("① 삼성전자 쏠림 점검")]),
        ("table", [[[B.text(c)] for c in r] for r in table]),
        ("paragraph", [B.text(message)]),
        ("paragraph", [B.text(f"KODEX 200의 삼성전자 비중 {ETF_SAMSUNG_WEIGHT['069500']:.2%} "
                              f"({WEIGHT_DATE} 기준 고정값)", color="gray")]),
        ("heading_3", [B.text("② 손절 기준 점검 (개별종목)")]),
        ("table", rows) if len(rows) > 1 else ("paragraph", [B.text("점검할 개별종목이 없습니다.")]),
        ("paragraph", [B.text(note, color="gray")]),
    ]


def sync(api: Notion, holdings, trades, price_of, close) -> None:
    """'분류별 비율' 아래, 데이터베이스 위에 분석 구역을 만들고 이후에는 제자리 갱신."""
    close = _cached(close)
    content = build(holdings, trades, price_of, close)
    top = api.children(config.PAGE_ID)
    heading = next((b for b in top if b["type"] == "heading_2"
                    and page.text_of(b) == HEADING), None)
    if heading is None:
        first_db = next((i for i, b in enumerate(top) if b["type"] == "child_database"), len(top))
        heading = api.append(config.PAGE_ID, [B.block("heading_2", [B.text(HEADING)])],
                             top[first_db - 1]["id"])[0]
        old = []
    else:
        start = top.index(heading) + 1
        end = start
        while end < len(top) and top[end]["type"] not in ("child_database", "heading_2"):
            end += 1
        old = top[start:end]
    page.reconcile(api, old, content, heading["id"])


def _cached(close):
    seen = {}

    def get(symbol, day):
        if (symbol, day) not in seen:
            seen[symbol, day] = close(symbol, day)
        return seen[symbol, day]

    return get
