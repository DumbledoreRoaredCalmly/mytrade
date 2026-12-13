"""Notion REST API 최소 클라이언트. 매매일기·매매일지로 향하는 쓰기 요청은 여기서 차단한다."""
import json
import time
import urllib.error
import urllib.request

API = "https://api.notion.com/v1"
VERSION = "2026-03-11"


def norm(i: str) -> str:
    return i.replace("-", "").lower()


class ReadOnlyViolation(RuntimeError):
    pass


class Notion:
    def __init__(self, token: str):
        self.token = token
        self.protected: set[str] = set()
        self.writes = 0

    def protect(self, *ids: str) -> None:
        self.protected.update(norm(i) for i in ids)

    def _guard(self, method: str, path: str, body) -> None:
        if method == "GET" or (method == "POST" and path.split("?")[0].endswith("/query")):
            return
        targets = [norm(p) for p in path.split("?")[0].split("/")]
        parent = (body or {}).get("parent", {})
        targets += [norm(v) for k, v in parent.items() if k.endswith("_id")]
        if self.protected.intersection(targets):
            raise ReadOnlyViolation(f"읽기 전용 기록에 대한 쓰기 차단: {method} {path}")
        self.writes += 1

    def request(self, method: str, path: str, body=None) -> dict:
        self._guard(method, path, body)
        return self._send(method, path, body)

    def _send(self, method: str, path: str, body) -> dict:
        data = None if body is None else json.dumps(body).encode()
        headers = {"Authorization": f"Bearer {self.token}", "Notion-Version": VERSION,
                   "Content-Type": "application/json"}
        for attempt in range(5):
            req = urllib.request.Request(API + path, data=data, headers=headers, method=method)
            try:
                with urllib.request.urlopen(req, timeout=30) as res:
                    return json.load(res)
            except urllib.error.HTTPError as e:
                # 429는 처리 전 거절이라 재시도해도 중복이 없다. 5xx는 읽기와 PATCH만 재시도.
                retry = e.code == 429 or (e.code >= 500 and method != "POST")
                if not retry or attempt == 4:
                    raise RuntimeError(f"Notion {method} {path} -> {e.code}: {e.read().decode()}") from e
                time.sleep(float(e.headers.get("Retry-After") or 2 ** attempt))
        raise AssertionError("unreachable")

    def _paginate(self, method: str, path: str) -> list:
        results, cursor = [], None
        while True:
            if method == "GET":
                url = path + "?page_size=100" + (f"&start_cursor={cursor}" if cursor else "")
                page = self.request("GET", url)
            else:
                body = {"page_size": 100, **({"start_cursor": cursor} if cursor else {})}
                page = self.request("POST", path, body)
            results += page["results"]
            if not page.get("has_more"):
                return results
            cursor = page["next_cursor"]

    def children(self, block_id: str) -> list:
        return self._paginate("GET", f"/blocks/{block_id}/children")

    def query(self, data_source_id: str) -> list:
        return self._paginate("POST", f"/data_sources/{data_source_id}/query")

    def data_source_id(self, database_id: str) -> str:
        return self.request("GET", f"/databases/{database_id}")["data_sources"][0]["id"]

    def append(self, parent_id: str, blocks: list, after: str | None = None) -> list:
        body = {"children": blocks}
        if after:
            body["position"] = {"type": "after_block", "after_block": {"id": after}}
        return self.request("PATCH", f"/blocks/{parent_id}/children", body)["results"]
