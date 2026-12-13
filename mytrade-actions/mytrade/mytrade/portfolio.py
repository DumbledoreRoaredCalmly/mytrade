"""매매기록 -> 보유주식 계산 (순수 함수).

매 실행마다 전체 기록을 날짜순으로 다시 계산한다. 누적 갱신과 결과가 같고,
기록을 고치거나 지워도 항상 일치하며, 두 번 실행해도 중복 반영이 없다.
"""
from dataclasses import dataclass

from .records import Trade


@dataclass
class Holding:
    name: str
    ticker: str
    category: str
    qty: float
    avg: float          # 매입가(1주당, 수량 가중평균)
    price: float = 0.0  # 평가단가(현재가)

    @property
    def cost(self) -> float:
        return self.qty * self.avg

    @property
    def value(self) -> float:
        return self.qty * self.price

    @property
    def profit(self) -> float:
        return self.value - self.cost

    @property
    def rate(self) -> float:
        return self.profit / self.cost if self.cost else 0.0


def build_holdings(trades: list[Trade]) -> list[Holding]:
    held: dict[str, Holding] = {}
    # 같은 날짜는 입력 시각순, 입력 시각(분 단위)까지 같으면 매수를 먼저 처리
    for t in sorted(trades, key=lambda t: (t.date, t.created, t.side == "매도")):
        h = held.get(t.ticker)
        if t.side == "매수":
            if h is None:
                held[t.ticker] = Holding(t.name, t.ticker, t.category, t.qty, t.price)
            else:
                h.avg = (h.qty * h.avg + t.qty * t.price) / (h.qty + t.qty)
                h.qty += t.qty
        else:
            if h is None or t.qty > h.qty + 1e-9:
                raise ValueError(f"{t.date} {t.name} 매도수량 {t.qty:g}주가 "
                                 f"보유수량 {h.qty if h else 0:g}주보다 많습니다. 매매일지를 확인하세요.")
            h.qty -= t.qty
            if h.qty <= 1e-9:
                del held[t.ticker]
    return list(held.values())
