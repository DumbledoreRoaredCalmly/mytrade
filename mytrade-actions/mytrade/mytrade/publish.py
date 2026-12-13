"""차트 이미지를 public 저장소(mychart)에 올리고 이미지 주소를 돌려준다."""
import base64
import hashlib
import json
import urllib.error
import urllib.request

PATH = "chart.png"


def _api(token: str, method: str, url: str, body=None) -> dict | None:
    req = urllib.request.Request(
        url, method=method, data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "User-Agent": "mytrade"})
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            return json.load(res)
    except urllib.error.HTTPError as e:
        if method == "GET" and e.code == 404:  # 아직 올린 적 없음
            return None
        raise RuntimeError(f"GitHub {method} {url} -> {e.code}: {e.read().decode()}") from e


def publish(token: str, repo: str, png: bytes) -> str:
    """내용이 바뀐 때에만 커밋한다. 주소 끝의 ?v= 로 예전 이미지 캐시를 피한다."""
    url = f"https://api.github.com/repos/{repo}/contents/{PATH}"
    sha = hashlib.sha1(b"blob %d\0" % len(png) + png).hexdigest()  # git blob SHA
    current = _api(token, "GET", url)
    if current is None or current["sha"] != sha:
        body = {"message": "update chart", "content": base64.b64encode(png).decode()}
        if current:
            body["sha"] = current["sha"]
        current = _api(token, "PUT", url, body)["content"]
    return f"{current['download_url']}?v={sha[:10]}"
