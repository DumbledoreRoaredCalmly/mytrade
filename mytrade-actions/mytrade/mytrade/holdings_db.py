"""'보유주식' 데이터베이스 생성·열 점검·행 동기화."""
import logging

from . import config
from .notion import Notion
from .portfolio import Holding
from .records import value

log = logging.getLogger("mytrade")

TITLE = "종목이름"
WON = {"number": {"format": "won"}}
COLUMNS = {  # 표시 순서
    "티커": {"rich_text": {}},
    "평가금액": WON,
    "수익": WON,
    "수익률": {"number": {"format": "percent"}},
    "보유수량": {"number": {"format": "number"}},
    "매입가": WON,
    "평가단가": WON,
    "분류": {"select": {"options": [{"name": n} for n in
                                  ["국내종목", "국내ETF", "해외종목", "국내ETF-해외", "해외ETF"]]}},
}


def find(blocks: list) -> str | None:
    for b in blocks:
        if b["type"] == "child_database" and b["child_database"]["title"] == config.HOLDINGS_DB_TITLE:
            return b["id"]
    return None


def ensure(api: Notion, database_id: str | None) -> str:
    """DB가 없으면 만들고, 열이 빠졌으면 채운 뒤 data_source_id를 돌려준다."""
    if database_id is None:
        database_id = api.request("POST", "/databases", {
            "parent": {"type": "page_id", "page_id": config.PAGE_ID},
            "title": [{"type": "text", "text": {"content": config.HOLDINGS_DB_TITLE}}],
            "is_inline": True,
            "initial_data_source": {"properties": {"이름": {"title": {}}, **COLUMNS}},
        })["id"]
        log.info("'보유주식' 데이터베이스 생성")
    ds = api.data_source_id(database_id)
    props = api.request("GET", f"/data_sources/{ds}")["properties"]
    changes = {}
    title_name = next(n for n, p in props.items() if p["type"] == "title")
    if title_name != TITLE:  # 새 열을 만들지 않고 기본 제목 열의 이름을 바꾼다
        changes[title_name] = {"name": TITLE}
    changes.update({n: s for n, s in COLUMNS.items() if n not in props})
    if changes:
        api.request("PATCH", f"/data_sources/{ds}", {"properties": changes})
        props = api.request("GET", f"/data_sources/{ds}")["properties"]
    wrong = [n for n, s in {TITLE: {"title": {}}, **COLUMNS}.items()
             if props.get(n, {}).get("type") != next(iter(s))]
    if wrong:
        raise RuntimeError(f"'보유주식' 열이 없거나 형식이 다릅니다: {wrong}")
    return ds


def row_values(h: Holding) -> dict:
    return {TITLE: h.name, "티커": h.ticker, "평가금액": round(h.value), "수익": round(h.profit),
            "수익률": round(h.rate, 6), "보유수량": h.qty, "매입가": round(h.avg, 2),
            "평가단가": round(h.price, 2), "분류": h.category}


def _payload(name: str, v):
    if name in (TITLE, "티커"):
        key = "title" if name == TITLE else "rich_text"
        return {key: [{"type": "text", "text": {"content": v}}]}
    if name == "분류":
        return {"select": {"name": v}}
    return {"number": v}


def previous_prices(rows: list) -> dict:
    out = {}
    for r in rows:
        p = {k: value(v) for k, v in r["properties"].items()}
        if p.get("티커") and p.get("평가단가"):
            out[p["티커"]] = p["평가단가"]
    return out


def sync_rows(api: Notion, ds: str, rows: list, holdings: list[Holding]) -> None:
    existing, stale = {}, []
    for r in rows:
        ticker = value(r["properties"]["티커"])
        if ticker in existing or not ticker:
            stale.append(r)
        else:
            existing[ticker] = r
    for h in holdings:
        want = row_values(h)
        row = existing.pop(h.ticker, None)
        if row is None:
            api.request("POST", "/pages", {"parent": {"type": "data_source_id", "data_source_id": ds},
                                           "properties": {n: _payload(n, v) for n, v in want.items()}})
            continue
        diff = {n: _payload(n, v) for n, v in want.items() if value(row["properties"][n]) != v}
        if diff:
            api.request("PATCH", f"/pages/{row['id']}", {"properties": diff})
    for row in stale + list(existing.values()):  # 전량 매도 종목 제거
        api.request("PATCH", f"/pages/{row['id']}", {"in_trash": True})
