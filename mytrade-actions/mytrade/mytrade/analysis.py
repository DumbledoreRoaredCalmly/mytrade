"""나의 추가 분석: ① 삼성전자 쏠림(ETF 속 삼성전자 포함) ② 개별종목 손절 기준 점검.

각 블록은 '왜 만들었나' 한 줄, 표, 차트 이미지(mychart 저장소)로 이루어진다.
"""
import logging
from datetime import date, timedelta

from . import blocks as B
from . import chart, config, page
from .notion import Notion
from .portfolio import Holding
from .records import Trade

log = logging.getLogger("mytrade")

HEADING = "🔍 나의 추가 분석"
CONCENTRATION_PNG = "samsung-concentration.png"
STOPLOSS_PNG = "stop-loss-check.png"

WHY_CONCENTRATION = ("왜 만들었나: 삼성전자를 직접 사면서 KODEX 200도 사고 있어서, "
                     "ETF 안에 든 삼성전자까지 합치면 한 종목에 얼마나 쏠렸는지 보려고")
WHY_STOPLOSS = ("왜 만들었나: 수업의 투자 원칙(종목은 지수 대비 -5% 주의, -10% 이상 손절)을 "
                "내 삼성전자에 매시간 자동으로 적용해 보려고")

# ① 쏠림: 편입 비중은 자동 조회가 아니라 고정값이다. 가끔 새 값으로 바꾼다.
SAMSUNG = "005930"
ETF_SAMSUNG_WEIGHT = {"069500": 0.3434}  # KODEX 200 (삼성자산운용 발표, 2026-11-18)
WEIGHT_DATE = "2026-11-18"
LIMIT = 0.30  # 실질 비중이 30%를 넘으면 경고

# ② 손절: 개별종목만 점검하고 지수 ETF는 제외. (비교 ETF 티커, 분류, 이름)
BENCHMARK = {"국내종목": ("069500", "국내ETF", "KODEX 200"),
             "해외종목": ("360750", "국내ETF-해외", "TIGER 미국S&P500")}
WATCH, CUT = -0.05, -0.10  # 지수 대비

# 차트 색 (dataviz 기본 팔레트: 계열 1·2, 상태색)
BLUE, BLUE_LIGHT, ORANGE, GRAY = "#257de0", "#84b9f3", "#f47230", "#d9d9d9"
WARN, CRIT, INK, MUTED = "#fbb315", "#dc3c3d", "#222222", "#6b6b6b"


# -- 가격 ------------------------------------------------------------------
def history(symbol: str, start: str) -> dict[str, float]:
    """start 이후 일별 종가 {YYYY-MM-DD: 종가}."""
    import FinanceDataReader as fdr

    closes = fdr.DataReader(symbol, start)["Close"].dropna()
    return {d.strftime("%Y-%m-%d"): float(v) for d, v in closes.items()}


def close_on(symbol: str, day: str) -> float:
    """day(YYYY-MM-DD) 또는 그 직전 거래일의 종가."""
    import FinanceDataReader as fdr

    end = date.fromisoformat(day)
    closes = fdr.DataReader(symbol, (end - timedelta(days=14)).isoformat(), day)["Close"].dropna()
    if closes.empty:
        raise LookupError(f"{symbol}: {day} 무렵의 가격이 없습니다")
    return float(closes.iloc[-1])


# -- ① 쏠림 ----------------------------------------------------------------
def samsung_exposure(holdings: list[Holding]) -> tuple[float, float, float]:
    """(직접 보유액, ETF 속 삼성전자 금액, 전체 평가금액)"""
    direct = sum(h.value for h in holdings if h.ticker == SAMSUNG)
    inside = sum(h.value * ETF_SAMSUNG_WEIGHT.get(h.ticker, 0) for h in holdings)
    return direct, inside, sum(h.value for h in holdings)


def concentration_png(direct: float, inside: float, total: float) -> bytes:
    """전체 평가금액을 100으로 둔 가로 막대 하나: 직접 / ETF 속 / 그 외, 기준선 30%."""
    plt = chart.pyplot()
    parts = [("삼성전자 직접", direct / total * 100, BLUE, "white"),
             ("KODEX 200 속 삼성전자", inside / total * 100, BLUE_LIGHT, INK),
             ("그 외", (total - direct - inside) / total * 100, GRAY, INK)]
    fig, ax = plt.subplots(figsize=(8, 2.6), dpi=130)
    left = 0.0
    for name, pct, color, ink in parts:
        ax.barh(0, pct, left=left, height=0.5, color=color, edgecolor="white", linewidth=2)
        if pct >= 6:
            ax.text(left + pct / 2, 0, f"{pct:.1f}%", ha="center", va="center",
                    color=ink, fontsize=12, fontweight="bold")
        left += pct
    ax.axvline(LIMIT * 100, color=CRIT, linestyle="--", linewidth=1.5)
    ax.text(LIMIT * 100, 0.42, f"기준 {LIMIT:.0%}", color=INK, ha="center", fontsize=10)
    share = (direct + inside) / total * 100
    ax.set_title(f"삼성전자 실질 비중 {share:.1f}% (전체 평가금액 = 100%)",
                 fontsize=14, fontweight="bold", loc="left")
    ax.set_xlim(0, 100)
    ax.set_ylim(-0.45, 0.6)
    ax.set_yticks([])
    ax.set_xticks(range(0, 101, 20), [f"{x}%" for x in range(0, 101, 20)], color=MUTED)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRAY)
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for _, _, c, _ in parts]
    ax.legend(handles, [n for n, *_ in parts], loc="upper center", bbox_to_anchor=(0.5, -0.28),
              ncol=3, frameon=False, fontsize=10)
    fig.tight_layout()
    return chart.png(fig)


# -- ② 손절 ----------------------------------------------------------------
def _replay(trades: list[Trade], ticker: str, bench: str, close):
    """매매를 날짜순으로 넘기며 (날짜, 보유수량, 매입금액, 비교 ETF 수량)을 내놓는다."""
    qty = cost = units = 0.0
    mine = sorted((t for t in trades if t.ticker == ticker),
                  key=lambda t: (t.date, t.created, t.side == "매도"))
    for t in mine:
        if t.side == "매수":
            qty += t.qty
            cost += t.qty * t.price
            units += t.qty * t.price / close(bench, t.date)
        else:
            keep = max(0.0, 1 - t.qty / qty)
            qty, cost, units = qty * keep, cost * keep, units * keep
        yield t.date, qty, cost, units


def benchmark_rate(trades: list[Trade], ticker: str, bench: str, now_price: float,
                   close) -> float:
    """같은 날 같은 돈으로 비교 ETF를 샀다면 지금 수익률이 얼마인지."""
    *_, (_, _, cost, units) = _replay(trades, ticker, bench, close)
    return units * now_price / cost - 1


def gap_series(trades, ticker, bench, close, hist) -> list[tuple[str, float, float]]:
    """일별 (날짜, 내 수익률, 비교 수익률). 그날까지의 매매만 반영한다."""
    steps = list(_replay(trades, ticker, bench, close))
    mine, other = hist(ticker, steps[0][0]), hist(bench, steps[0][0])
    out, i, state = [], 0, None
    for day in sorted(set(mine) & set(other)):
        while i < len(steps) and steps[i][0] <= day:
            state = steps[i]
            i += 1
        if state and state[2] > 0:
            _, qty, cost, units = state
            out.append((day, qty * mine[day] / cost - 1, units * other[day] / cost - 1))
    return out


def stoploss_png(series: dict[str, tuple[str, list]]) -> bytes:
    """위: 내 수익률 vs 같은 돈으로 산 지수 ETF 수익률 / 아래: 차이(%p)와 기준선."""
    plt = chart.pyplot()
    from matplotlib import dates as mdates
    from datetime import datetime

    fig, (top, bottom) = plt.subplots(2, 1, figsize=(8, 6.4), dpi=130, sharex=True,
                                      gridspec_kw={"height_ratios": [1.3, 1]})
    low = -12.0
    for name, (label, rows) in series.items():
        days = [datetime.fromisoformat(d) for d, *_ in rows]
        mine = [m * 100 for _, m, _ in rows]
        other = [o * 100 for _, _, o in rows]
        gap = [a - b for a, b in zip(mine, other)]
        low = min(low, min(gap) - 2)
        top.plot(days, mine, color=BLUE, linewidth=2, label=f"{name} (내 수익률)")
        top.plot(days, other, color=ORANGE, linewidth=2, label=f"같은 돈으로 {label}")
        top.annotate(f"{mine[-1]:+.1f}%", (days[-1], mine[-1]), xytext=(5, 0),
                     textcoords="offset points", va="center", fontsize=10, color=INK)
        top.annotate(f"{other[-1]:+.1f}%", (days[-1], other[-1]), xytext=(5, 0),
                     textcoords="offset points", va="center", fontsize=10, color=INK)
        bottom.plot(days, gap, color=INK, linewidth=2, label=f"{name} 차이")
        bottom.annotate(f"{gap[-1]:+.1f}%p", (days[-1], gap[-1]), xytext=(5, 0),
                        textcoords="offset points", va="center", fontsize=10, color=INK)
    top.axhline(0, color=GRAY, linewidth=1)
    top.set_ylabel("수익률 (%)", color=MUTED)
    top.legend(loc="lower left", frameon=False, fontsize=10)
    top.set_title("손절 기준 점검: 내 종목 vs 지수 ETF", fontsize=14, fontweight="bold", loc="left")

    bottom.axhspan(CUT * 100, WATCH * 100, color=WARN, alpha=0.18, linewidth=0)
    bottom.axhspan(low, CUT * 100, color=CRIT, alpha=0.12, linewidth=0)
    bottom.axhline(0, color=GRAY, linewidth=1)
    for y, text in ((WATCH * 100, "주의 -5%p"), (CUT * 100, "손절 검토 -10%p")):
        bottom.axhline(y, color=MUTED, linestyle="--", linewidth=1)
        bottom.text(0.005, y - 0.4, text,
                    transform=bottom.get_yaxis_transform(), va="top", fontsize=9, color=INK)
    bottom.set_ylim(low, max(4.0, bottom.get_ylim()[1]))
    bottom.set_ylabel("차이 (%p)", color=MUTED)
    bottom.xaxis.set_major_formatter(mdates.DateFormatter("%m/%d"))
    for ax in (top, bottom):
        ax.grid(axis="y", color="#eeeeee", linewidth=1)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        ax.spines["left"].set_color(GRAY)
        ax.spines["bottom"].set_color(GRAY)
        ax.tick_params(colors=MUTED)
    fig.tight_layout()
    return chart.png(fig)


def verdict(gap: float) -> str:
    if gap <= CUT:
        return "🚨 손절 검토"
    if gap <= WATCH:
        return "👀 주의"
    return "✅ 유지"


def stop_loss_rows(holdings, trades, price_of, close) -> list:
    rows = [[[B.text(c)] for c in ["종목이름", "내 수익률", "비교 대상", "비교 수익률", "차이", "판단"]]]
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


# -- 페이지 ----------------------------------------------------------------
def _chart(make, upload, path):
    """차트를 만들어 올리고 주소를 돌려준다. 실패하면 None (기존 이미지 유지)."""
    if not upload:
        return None
    try:
        return upload(make(), path)
    except Exception as e:
        log.warning("%s 차트 생략: %s", path, e)
        return None


def build(holdings, trades, price_of, close, upload, hist) -> list:
    """[(블록 종류, 내용)] — page.reconcile 형식. 이미지 내용이 None이면 기존 것을 쓴다."""
    gray = lambda s: [B.text(s, color="gray")]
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
    first = [("heading_3", [B.text("① 삼성전자 쏠림 점검")]),
             ("paragraph", [B.text(WHY_CONCENTRATION, italic=True)]),
             ("table", [[[B.text(c)] for c in r] for r in table])]
    if total:
        first.append(("image", _chart(lambda: concentration_png(direct, inside, total),
                                      upload, CONCENTRATION_PNG)))
    first += [("paragraph", [B.text(message)]),
              ("paragraph", gray(f"KODEX 200의 삼성전자 비중 {ETF_SAMSUNG_WEIGHT['069500']:.2%} "
                                 f"({WEIGHT_DATE} 기준 고정값)"))]

    rows = stop_loss_rows(holdings, trades, price_of, close)
    note = (f"기준: 비교 대상보다 {abs(WATCH):.0%}p 이상 낮으면 주의, {abs(CUT):.0%}p 이상 낮으면 "
            "손절 검토. 비교 대상은 같은 날 같은 금액을 샀다고 가정합니다. 지수 ETF는 점검에서 제외합니다. "
            "차트는 그날까지의 매매만 반영한 일별 종가 기준입니다.")
    second = [("heading_3", [B.text("② 손절 기준 점검 (개별종목)")]),
              ("paragraph", [B.text(WHY_STOPLOSS, italic=True)])]
    if len(rows) > 1:
        second.append(("table", rows))

        def make():
            series = {}
            for h in holdings:
                if h.category in BENCHMARK:
                    bench, _, label = BENCHMARK[h.category]
                    series[h.name] = (label, gap_series(trades, h.ticker, bench, close, hist))
            return stoploss_png(series)

        second.append(("image", _chart(make, upload, STOPLOSS_PNG)))
    else:
        second.append(("paragraph", [B.text("점검할 개별종목이 없습니다.")]))
    second.append(("paragraph", gray(note)))
    return first + second


def sync(api: Notion, holdings, trades, price_of, close, upload=None, hist=None) -> None:
    """'분류별 비율' 아래, 데이터베이스 위에 분석 구역을 만들고 이후에는 제자리 갱신."""
    close, hist = _cached(close), _cached(hist or history)
    content = build(holdings, trades, price_of, close, upload, hist)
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
    # 차트를 이번에 못 만들었으면 그 자리의 기존 이미지 주소를 그대로 쓰고, 없으면 뺀다.
    previous = [b["image"].get("external", {}).get("url") for b in old if b["type"] == "image"]
    resolved, n = [], 0
    for kind, value in content:
        if kind == "image":
            url = value or (previous[n] if n < len(previous) else None)
            n += 1
            if url is None:
                continue
            value = url
        resolved.append((kind, value))
    page.reconcile(api, old, resolved, heading["id"])


def _cached(fn):
    seen = {}

    def get(*args):
        if args not in seen:
            seen[args] = fn(*args)
        return seen[args]

    return get
