"""블록 생성과 '바뀐 것만' 제자리 갱신."""
import re

from .notion import Notion
from .records import plain

PLAIN = {"bold": False, "italic": False, "strikethrough": False, "underline": False,
         "code": False, "color": "default"}


def text(content: str, link: str | None = None, **style) -> dict:
    t = {"content": content}
    if link:
        t["link"] = {"url": link}
    return {"type": "text", "text": t, "annotations": {**PLAIN, **style}}


def signed(content: str) -> dict:
    """+는 빨강, -는 파랑."""
    color = "red" if content.startswith("+") else "blue" if content.startswith("-") else "default"
    return text(content, color=color)


def clean(rich: list) -> list:
    """읽어 온 rich_text를 쓰기 형식으로 변환."""
    out = []
    for r in rich:
        content = r.get("plain_text", r.get("text", {}).get("content", ""))
        link = r.get("href") or (r.get("text", {}).get("link") or {}).get("url")
        style = {**PLAIN, **r.get("annotations", {})}
        if re.fullmatch(r"[+-][\d.,]+%", content) and style["color"] == "default":
            style["color"] = "red" if content[0] == "+" else "blue"
        out.append(text(content, link, **style))
    return out


def key(rich: list) -> list:
    """비교용. Notion이 나눠 놓은 같은 서식의 조각은 합친다."""
    out: list = []
    for r in clean(rich):
        style = ((r["text"].get("link") or {}).get("url"), tuple(sorted(r["annotations"].items())))
        if out and out[-1][1] == style:
            out[-1][0] += r["text"]["content"]
        else:
            out.append([r["text"]["content"], style])
    return out


def block(kind: str, rich: list) -> dict:
    return {"object": "block", "type": kind, kind: {"rich_text": rich}}


def image(url: str) -> dict:
    return {"object": "block", "type": "image", "image": {"type": "external", "external": {"url": url}}}


def row(cells: list) -> dict:
    return {"object": "block", "type": "table_row", "table_row": {"cells": cells}}


def table(rows: list) -> dict:
    return {"object": "block", "type": "table",
            "table": {"table_width": len(rows[0]), "has_column_header": True,
                      "has_row_header": False, "children": [row(c) for c in rows]}}


def set_text(api: Notion, existing: dict, rich: list) -> None:
    kind = existing["type"]
    if key(existing[kind]["rich_text"]) != key(rich):
        api.request("PATCH", f"/blocks/{existing['id']}", {kind: {"rich_text": rich}})


def set_rows(api: Notion, table_id: str, rows: list) -> None:
    """표 블록은 그대로 두고 행만 갱신·추가·삭제한다."""
    current = api.children(table_id)
    for old, cells in zip(current, rows):
        if [key(c) for c in old["table_row"]["cells"]] != [key(c) for c in cells]:
            api.request("PATCH", f"/blocks/{old['id']}", {"table_row": {"cells": cells}})
    if len(rows) > len(current):
        api.append(table_id, [row(c) for c in rows[len(current):]])
    for old in current[len(rows):]:
        api.request("DELETE", f"/blocks/{old['id']}")


def header(api: Notion, table_id: str) -> list:
    rows = api.children(table_id)
    return [plain(c) for c in rows[0]["table_row"]["cells"]] if rows else []
