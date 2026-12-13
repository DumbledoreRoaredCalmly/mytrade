"""메모리 안의 가짜 Notion. 실제 API의 요청/응답 모양 중 프로그램이 쓰는 부분만 흉내낸다."""
import copy
import itertools

from mytrade import config
from mytrade.notion import Notion, norm


def rich(content, link=None, **style):
    return {"type": "text", "plain_text": content, "href": link,
            "text": {"content": content, "link": {"url": link} if link else None},
            "annotations": {"bold": False, "italic": False, "strikethrough": False,
                            "underline": False, "code": False, "color": "default", **style}}


def prop(kind, v):
    if kind in ("title", "rich_text"):
        v = [rich(v)] if v else []
    elif kind == "select":
        v = {"name": v} if v else None
    elif kind == "date":
        v = {"start": v}
    elif kind == "relation":
        v = [{"id": i} for i in v]
    return {"type": kind, kind: v}


class Fake(Notion):
    def __init__(self):
        super().__init__("test-token")
        self.ids = (f"id{n}" for n in itertools.count(1))
        self.kids = {norm(config.PAGE_ID): []}
        self.blocks, self.pages, self.sources, self.dbs, self.log = {}, {}, {}, {}, []

    # -- 준비용 ---------------------------------------------------------
    def add_db(self, dbid, ds, title, props):
        self.dbs[norm(dbid)] = ds
        self.sources[ds] = {"properties": {n: {"type": t} for n, t in props.items()}, "rows": []}

    def add_row(self, ds, values, created="2026-12-13T11:00:00.000Z"):
        types = self.sources[ds]["properties"]
        rid = next(self.ids)
        self.pages[rid] = {"id": rid, "created_time": created, "in_trash": False,
                           "properties": {n: prop(t["type"], values.get(n)) for n, t in types.items()}}
        self.sources[ds]["rows"].append(rid)
        return rid

    def add_block(self, parent, block, at=None):
        b = copy.deepcopy(block)
        b["id"] = block.get("id") or next(self.ids)
        kind = b["type"]
        children = b[kind].pop("children", [])
        self._readable(b)
        self.blocks[b["id"]] = b
        lst = self.kids.setdefault(norm(parent), [])
        lst.insert(len(lst) if at is None else at, b["id"])
        for c in children:
            self.add_block(b["id"], c)
        return b

    @staticmethod
    def _readable(b):
        body = b[b["type"]]
        for cell in body.get("cells", []) + [body.get("rich_text", [])]:
            for r in cell:
                r["plain_text"] = r["text"]["content"]
                r["href"] = (r["text"].get("link") or {}).get("url")

    # -- API ------------------------------------------------------------
    def _send(self, method, path, body):
        path = path.split("?")[0]
        parts = path.strip("/").split("/")
        if method != "GET" and not path.endswith("/query"):
            self.log.append((method, path))
        page = lambda r: {"results": copy.deepcopy(r), "has_more": False}
        if parts[0] == "blocks" and len(parts) == 3:
            parent = norm(parts[1])
            if method == "GET":
                return page([self.blocks[i] for i in self.kids.get(parent, [])])
            at = None
            if "position" in body:
                at = self.kids[parent].index(body["position"]["after_block"]["id"]) + 1
            made = []
            for n, child in enumerate(body["children"]):
                made.append(self.add_block(parts[1], child, None if at is None else at + n))
            return page(made)
        if parts[0] == "blocks":
            if method == "DELETE":
                for lst in self.kids.values():
                    if parts[1] in lst:
                        lst.remove(parts[1])
                return self.blocks.pop(parts[1])
            b = self.blocks[parts[1]]
            b[b["type"]].update(copy.deepcopy(body[b["type"]]))
            self._readable(b)
            return b
        if parts[0] == "databases":
            if method == "GET":
                return {"data_sources": [{"id": self.dbs[norm(parts[1])]}]}
            dbid, ds = next(self.ids), next(self.ids)
            # 열이 빠진 채 생성되는 상황을 재현: 제목 열만 만든다
            self.add_db(dbid, ds, "", {"이름": "title"})
            self.add_block(config.PAGE_ID, {"id": dbid, "type": "child_database", "child_database":
                                            {"title": body["title"][0]["text"]["content"]}})
            return {"id": dbid}
        if parts[0] == "data_sources":
            src = self.sources[parts[1]]
            if method == "POST":
                return page([self.pages[i] for i in src["rows"] if not self.pages[i]["in_trash"]])
            if method == "PATCH":
                for name, spec in body["properties"].items():
                    if "name" in spec:
                        src["properties"][spec["name"]] = src["properties"].pop(name)
                    else:
                        src["properties"][name] = {"type": next(iter(spec))}
            return {"properties": copy.deepcopy(src["properties"])}
        if parts[0] == "pages":
            if method == "POST":
                ds = body["parent"]["data_source_id"]
                rid = self.add_row(ds, {})
                self.pages[rid]["properties"].update(self._props(body["properties"]))
                return self.pages[rid]
            row = self.pages[parts[1]]
            row["in_trash"] = body.get("in_trash", row["in_trash"])
            row["properties"].update(self._props(body.get("properties", {})))
            return row
        raise AssertionError((method, path))

    @staticmethod
    def _props(values):
        out = {}
        for n, v in values.items():
            kind = next(iter(v))
            value = copy.deepcopy(v[kind])
            if kind in ("title", "rich_text"):
                for r in value:
                    r["plain_text"] = r["text"]["content"]
            out[n] = {"type": kind, kind: value}
        return out

    # -- 확인용 ---------------------------------------------------------
    def render(self, parent=config.PAGE_ID):
        lines = []
        for i in self.kids.get(norm(parent), []):
            b = self.blocks[i]
            k = b["type"]
            if k == "table":
                for r in self.kids[norm(i)]:
                    lines.append("| " + " | ".join(
                        "".join(x["plain_text"] for x in c)
                        for c in self.blocks[r]["table_row"]["cells"]))
            elif k == "image":
                lines.append(f"[이미지] {b[k]['external']['url']}")
            elif k == "child_database":
                lines.append(f"[DB] {b[k]['title']}")
            else:
                lines.append("".join(x["plain_text"] for x in b[k]["rich_text"]))
        return "\n".join(lines)


def current_page():
    """2026-12-13 현재 Notion 페이지와 같은 상태."""
    from mytrade import blocks as B
    f = Fake()
    f.add_db(config.DIARY_DB_ID, "dsD", "매매일기", {"제목": "title", "날짜": "date"})
    f.add_db(config.TRADE_DB_ID, "dsT", "매매일지", {
        "종목이름": "title", "날짜": "date", "티커": "rich_text", "매수/매도": "select",
        "수량": "number", "단가": "number", "분류": "select", "사유": "rich_text",
        "매매일기": "relation"})
    d1 = f.add_row("dsD", {"제목": "매매일기 (2026-10-01)", "날짜": "2026-10-01"})
    d2 = f.add_row("dsD", {"제목": "매매일기 (2026-11-01)", "날짜": "2026-11-01"})
    calc = [["구분", "매입 금액", "10월 30일 평가 금액", "수익률"],
            ["매수 전", "499,040원", "406,340원", "-18.58%"],
            ["매수 후", "977,140원", "884,440원", "-9.49%"]]
    calc = [[[B.text(c)] for c in r] for r in calc]
    f.add_block(d2, B.block("paragraph", [B.text("11월 일기 본문")]))
    f.add_block(d2, B.block("paragraph", [B.text("계산 확인", bold=True)]))
    f.add_block(d2, B.table(calc))
    for diary, date, name, ticker, qty, price, cat in [
            (d1, "2026-10-01", "삼성전자", "005930", 1, 276000, "국내종목"),
            (d1, "2026-10-01", "KODEX 200", "069500", 2, 111520, "국내ETF"),
            (d2, "2026-10-30", "삼성전자", "005930", 1, 225000, "국내종목"),
            (d2, "2026-10-30", "TIGER 미국S&P500", "360750", 10, 25310, "국내ETF-해외")]:
        trade(f, diary, date, name, ticker, "매수", qty, price, cat)
    for b in [B.block("heading_2", [B.text("🗓️ 작성일자: 2026년 12월 13일")]),
              B.block("heading_2", [B.text("💰 총평가금액: 884,440원 ｜ 총수익 ｜ 총수익률")]),
              B.block("heading_2", [B.text("📔 매매일기 (2026-11-01) "),
                                    B.text("more", config.MORE_URL)]),
              B.block("paragraph", [B.text("11월 일기 본문")]),
              B.table([[[B.text(c)] for c in ["날짜", "종목이름", "티커", "매수/매도", "수량",
                                              "단가", "분류", "사유"]]]),
              B.block("paragraph", [B.text("계산 확인", bold=True)]),
              B.table(calc)]:
        f.add_block(config.PAGE_ID, b)
    for dbid, title in [(config.DIARY_DB_ID, "매매일기 DB"), (config.TRADE_DB_ID, "매매일지 DB")]:
        f.add_block(config.PAGE_ID, {"id": dbid, "type": "child_database",
                                     "child_database": {"title": title}})
    return f


def trade(f, diary, date, name, ticker, side, qty, price, category):
    return f.add_row("dsT", {"날짜": date, "종목이름": name, "티커": ticker, "매수/매도": side,
                             "수량": qty, "단가": price, "분류": category,
                             "사유": "적립", "매매일기": [diary] if diary else []})
