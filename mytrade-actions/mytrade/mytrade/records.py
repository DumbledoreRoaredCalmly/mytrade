"""매매일기·매매일지 읽기 전용 로더."""
import logging
from dataclasses import dataclass

log = logging.getLogger("mytrade")


@dataclass(frozen=True)
class Trade:
    date: str
    created: str
    name: str
    ticker: str
    side: str  # 매수 | 매도
    qty: float
    price: float
    category: str
    reason: str = ""


@dataclass(frozen=True)
class Diary:
    id: str
    title: str
    date: str
    created: str


def plain(rich: list) -> str:
    return "".join(t.get("plain_text", t.get("text", {}).get("content", "")) for t in rich or [])


def value(prop: dict):
    kind = prop["type"]
    v = prop[kind]
    if kind in ("title", "rich_text"):
        return plain(v).strip()
    if kind == "select":
        return v["name"] if v else ""
    if kind == "date":
        return v["start"][:10] if v else ""
    if kind == "relation":
        return [r["id"] for r in v]
    return v


def parse_trade(row: dict) -> Trade | None:
    p = {k: value(v) for k, v in row["properties"].items()}
    need = ["날짜", "종목이름", "티커", "매수/매도", "수량", "단가", "분류"]
    missing = [k for k in need if p.get(k) in (None, "")]
    if missing or p["매수/매도"] not in ("매수", "매도") or p["수량"] <= 0 or p["단가"] <= 0:
        log.warning("입력이 덜 된 매매기록 건너뜀: %s (확인할 항목: %s)",
                    p.get("종목이름") or row["id"], ", ".join(missing) or "값 범위")
        return None
    return Trade(p["날짜"], row["created_time"], p["종목이름"], p["티커"].upper(), p["매수/매도"],
                 p["수량"], p["단가"], p["분류"], p.get("사유", ""))


def latest_diary(rows: list) -> Diary | None:
    diaries = []
    for row in rows:
        p = {k: value(v) for k, v in row["properties"].items()}
        if p.get("제목") and p.get("날짜"):
            diaries.append(Diary(row["id"], p["제목"], p["날짜"], row["created_time"]))
    return max(diaries, key=lambda d: (d.date, d.created), default=None)
