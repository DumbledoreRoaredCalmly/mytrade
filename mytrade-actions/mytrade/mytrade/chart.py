"""분류별 평가금액 비율을 파이 차트 + 표 이미지 한 장으로 만든다."""
import io

from .portfolio import Holding

ORDER = ["국내종목", "국내ETF", "해외종목", "국내ETF-해외", "해외ETF"]
COLORS = dict(zip(ORDER, ["#e8833a", "#f2c14e", "#4c9f70", "#7b6cc4", "#d96c9a"]))


def by_category(holdings: list[Holding]) -> list[tuple[str, float, float]]:
    """[(분류, 평가금액, 비율%)] — 정해진 분류 순서."""
    sums: dict[str, float] = {}
    for h in holdings:
        sums[h.category] = sums.get(h.category, 0) + h.value
    total = sum(sums.values())
    names = sorted(sums, key=lambda n: ORDER.index(n) if n in ORDER else len(ORDER))
    return [(n, sums[n], sums[n] / total * 100) for n in names if total]


def pyplot():
    """한글 글꼴을 설정한 matplotlib.pyplot."""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import font_manager, pyplot as plt

    installed = {f.name for f in font_manager.fontManager.ttflist}
    korean = [f for f in ["NanumGothic", "Malgun Gothic", "Noto Sans CJK KR", "Noto Sans CJK JP"]
              if f in installed]
    if not korean:
        raise RuntimeError("한글 글꼴이 없습니다 (Ubuntu: fonts-nanum 설치 필요)")
    plt.rcParams["font.family"] = korean
    plt.rcParams["axes.unicode_minus"] = False
    return plt


def png(fig) -> bytes:
    out = io.BytesIO()
    fig.savefig(out, format="png")
    fig.clf()
    import matplotlib.pyplot as plt
    plt.close(fig)
    return out.getvalue()


def render(holdings: list[Holding]) -> bytes:
    """내용이 같으면 같은 PNG가 나오도록 시각 등 가변 정보는 넣지 않는다."""
    plt = pyplot()

    data = by_category(holdings)
    fig, (pie, tab) = plt.subplots(2, 1, figsize=(7, 8), dpi=130,
                                   gridspec_kw={"height_ratios": [2.4, 1]})
    fig.suptitle("분류별 평가금액 비율", fontsize=18, fontweight="bold")
    pie.axis("equal")
    tab.axis("off")
    if not data:
        pie.axis("off")
        pie.text(0.5, 0.5, "보유 종목 없음", ha="center", va="center", fontsize=15)
    else:
        pie.pie([v for _, v, _ in data], labels=[n for n, _, _ in data],
                colors=[COLORS.get(n, "#999999") for n, _, _ in data],
                autopct="%.1f%%", startangle=90, counterclock=False,
                wedgeprops={"edgecolor": "white", "linewidth": 2}, textprops={"fontsize": 12})
        rows = [[n, f"{round(v):,}원", f"{p:.1f}%"] for n, v, p in data]
        rows.append(["합계", f"{round(sum(v for _, v, _ in data)):,}원", "100.0%"])
        table = tab.table(cellText=rows, colLabels=["분류", "평가금액", "비율"],
                          cellLoc="center", loc="center")
        table.auto_set_font_size(False)
        table.set_fontsize(12)
        table.scale(1, 1.7)
        for (r, _), cell in table.get_celld().items():
            cell.set_edgecolor("#cccccc")
            if r in (0, len(rows)):
                cell.set_facecolor("#f0f0f0")
                cell.set_text_props(fontweight="bold")
    fig.tight_layout()
    out = io.BytesIO()
    fig.savefig(out, format="png")
    plt.close(fig)
    return out.getvalue()
