"""My Trading Log 본문 동기화: 상단 두 줄, 최근 매매일기·매매일지, 보유주식 표."""
import logging
from datetime import datetime

from . import blocks as B
from . import config
from .notion import Notion
from .portfolio import Holding
from .records import Diary, Trade, plain

log = logging.getLogger("mytrade")

TRADE_HEADER = ["날짜", "종목이름", "티커", "매수/매도", "수량", "단가", "분류", "사유"]
HOLDING_HEADER = ["종목이름", "티커", "평가금액", "수익", "수익률", "보유수량", "매입가",
                  "평가단가", "분류"]
TEXT_KINDS = {"paragraph", "heading_3", "bulleted_list_item", "numbered_list_item", "quote"}


def won(v: float) -> str:
    return f"{round(v):,}원"


def signed_won(v: float) -> str:
    return f"{round(v):+,}원" if round(v) else "0원"


def signed_pct(v: float) -> str:
    return f"{v * 100:+.2f}%" if round(v * 100, 2) else "0.00%"


def text_of(b: dict) -> str:
    return plain(b.get(b["type"], {}).get("rich_text", []))


def trade_rows(trades: list[Trade]) -> list:
    rows = [[[B.text(c)] for c in TRADE_HEADER]]
    for t in trades:
        rows.append([[B.text(c)] for c in (t.date, t.name, t.ticker, t.side, f"{t.qty:g}주",
                                           won(t.price), t.category, t.reason)])
    return rows


def holding_rows(holdings: list[Holding]) -> list:
    rows = [[[B.text(c)] for c in HOLDING_HEADER]]
    for h in holdings:
        rows.append([[B.text(h.name)], [B.text(h.ticker)], [B.text(won(h.value))],
                     [B.signed(signed_won(h.profit))], [B.signed(signed_pct(h.rate))],
                     [B.text(f"{h.qty:g}주")], [B.text(won(h.avg))], [B.text(won(h.price))],
                     [B.text(h.category)]])
    return rows


def diary_parts(api: Notion, diary: Diary) -> tuple[list, list]:
    """일기 본문을 (매매일지 표 위, 표 아래)로 나눈다. '계산 확인'부터가 아래."""
    head, tail = [], []
    for b in api.children(diary.id):
        api.protect(b["id"])
        if b["type"] == "table":
            rows = []
            for r in api.children(b["id"]):
                api.protect(r["id"])
                rows.append([B.clean(c) for c in r["table_row"]["cells"]])
            (tail if tail else head).append(("table", rows))
        elif b["type"] in TEXT_KINDS:
            item = (b["type"], B.clean(b[b["type"]]["rich_text"]))
            (tail if tail or text_of(b).strip().startswith("계산 확인") else head).append(item)
        else:
            log.warning("본문에 옮기지 않는 블록 형식: %s", b["type"])
    return head, tail


def section(api: Notion) -> tuple[list, dict, dict, dict, int, int]:
    """페이지 블록과 기준 위치들을 찾는다."""
    top = api.children(config.PAGE_ID)
    heads = [b for b in top if b["type"] == "heading_2"]
    try:
        date_line = next(b for b in heads if "작성일자" in text_of(b))
        total_line = next(b for b in heads if "총평가금액" in text_of(b))
        diary_head = next(b for b in heads if "매매일기" in text_of(b))
    except StopIteration:
        raise RuntimeError("상단 두 줄 또는 '매매일기' 제목을 찾지 못했습니다.") from None
    start = top.index(diary_head) + 1
    end = start
    while end < len(top) and top[end]["type"] != "child_database" \
            and text_of(top[end]) != config.HOLDINGS_HEADING:
        end += 1
    return top, date_line, total_line, diary_head, start, end


def sync_diary(api: Notion, diary: Diary, trades: list[Trade]) -> None:
    top, _, _, diary_head, start, end = section(api)
    B.set_text(api, diary_head, [B.text(f"📔 {diary.title} "), B.text("more", config.MORE_URL)])
    old = top[start:end]
    head, tail = diary_parts(api, diary)
    trade_table = next((b for b in old if b["type"] == "table"
                        and B.header(api, b["id"]) == TRADE_HEADER), None)

    # 매매일지 표를 기준으로 위/아래를 따로 맞춘다. 표 자체는 지우지 않는다.
    if trade_table is None:
        trade_table = api.append(config.PAGE_ID, [B.table(trade_rows(trades))], diary_head["id"])[0]
        above, below = [], old
    else:
        i = old.index(trade_table)
        above, below = old[:i], old[i + 1:]
        B.set_rows(api, trade_table["id"], trade_rows(trades))
    reconcile(api, above, head, diary_head["id"])
    reconcile(api, below, tail, trade_table["id"])


def reconcile(api: Notion, old: list, new: list, anchor: str) -> None:
    """old 블록들을 new 내용으로 맞춘다. 종류가 같으면 제자리 수정."""
    old = list(old)
    for kind, content in new:
        match = old[0] if old and old[0]["type"] == kind else None
        if match and kind == "table" and match["table"]["table_width"] != len(content[0]):
            match = None
        if match:
            old.pop(0)
            if kind == "table":
                B.set_rows(api, match["id"], content)
            elif kind == "image":
                if match["image"].get("external", {}).get("url") != content:
                    api.request("PATCH", f"/blocks/{match['id']}",
                                {"image": {"external": {"url": content}}})
            else:
                B.set_text(api, match, content)
            anchor = match["id"]
        else:
            made = (B.table(content) if kind == "table" else B.image(content) if kind == "image"
                    else B.block(kind, content))
            anchor = api.append(config.PAGE_ID, [made], anchor)[0]["id"]
    for b in old:  # 이전 일기에만 있던 블록
        api.request("DELETE", f"/blocks/{b['id']}")


def sync_holdings(api: Notion, holdings: list[Holding]) -> None:
    top, *_, end = section(api)
    rows = holding_rows(holdings)
    heading = next((b for b in top if b["type"] == "heading_2"
                    and text_of(b) == config.HOLDINGS_HEADING), None)
    if heading is None:
        api.append(config.PAGE_ID,
                   [B.block("heading_2", [B.text(config.HOLDINGS_HEADING)]), B.table(rows)],
                   top[end - 1]["id"])
        return
    following = top[top.index(heading) + 1:]
    if following and following[0]["type"] == "table":
        B.set_rows(api, following[0]["id"], rows)
    else:
        api.append(config.PAGE_ID, [B.table(rows)], heading["id"])


def sync_summary(api: Notion, holdings: list[Holding], now: datetime) -> None:
    """상단 두 줄. 실행할 때마다 작성일자(갱신 시각, KST)를 함께 갱신한다."""
    _, date_line, total_line, *_ = section(api)
    value = sum(h.value for h in holdings)
    cost = sum(h.cost for h in holdings)
    profit = value - cost
    rate = profit / cost if cost else 0.0
    total = [B.text("💰 총평가금액: " + won(value) + " ｜ 💵 총수익: "),
             B.signed(signed_won(profit)),
             B.text(f" ｜ {'📉' if profit < 0 else '🚀'} 총수익률: "), B.signed(signed_pct(rate))]
    B.set_text(api, total_line, total)
    B.set_text(api, date_line, [B.text(f"🗓️ 작성일자: {now:%Y년 %m월 %d일 %H:%M} KST")])


def sync_chart(api: Notion, url: str) -> None:
    """보유주식 표 아래의 '분류별 비율' 이미지. 주소가 바뀐 때에만 갱신한다."""
    top = api.children(config.PAGE_ID)
    image = {"object": "block", "type": "image",
             "image": {"type": "external", "external": {"url": url}}}
    heading = next((b for b in top if b["type"] == "heading_2"
                    and text_of(b) == config.CHART_HEADING), None)
    if heading is None:
        holdings = next(i for i, b in enumerate(top) if b["type"] == "heading_2"
                        and text_of(b) == config.HOLDINGS_HEADING)
        api.append(config.PAGE_ID,
                   [B.block("heading_2", [B.text(config.CHART_HEADING)]), image],
                   top[holdings + 1]["id"])  # 보유주식 표 바로 뒤
        return
    following = top[top.index(heading) + 1:]
    if following and following[0]["type"] == "image":
        old = following[0]["image"].get("external", {}).get("url")
        if old != url:
            api.request("PATCH", f"/blocks/{following[0]['id']}",
                        {"image": {"external": {"url": url}}})
    else:
        api.append(config.PAGE_ID, [image], heading["id"])
