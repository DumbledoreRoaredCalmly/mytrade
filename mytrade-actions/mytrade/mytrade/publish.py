"""차트 이미지를 public 저장소(mychart)의 같은 경로에 덮어쓰고 이미지 주소를 돌려준다."""
import base64
import json
import urllib.error
import urllib.request

from . import config

PATH = "category-ratio.png"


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


def publish(token: str, repo: str, png: bytes, path: str = PATH) -> str:
    """실행할 때마다 덮어쓰고, 주소 끝에 실행 시각(KST)을 붙여 링크를 바꾼다."""
    url = f"https://api.github.com/repos/{repo}/contents/{path}"
    current = _api(token, "GET", url)
    body = {"message": "update chart", "content": base64.b64encode(png).decode()}
    if current:
        body["sha"] = current["sha"]
    saved = _api(token, "PUT", url, body)["content"]
    return f"{saved['download_url']}?t={config.now_kst():%Y%m%d%H%M%S}"
