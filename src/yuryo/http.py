"""HTTP 取得まわり。標準ライブラリのみで動く（プロキシは環境変数に従う）."""

from __future__ import annotations

import hashlib
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

USER_AGENT = "yuryo-home-collector/0.1 (+https://github.com/muramiho/innerbeast)"
DEFAULT_TIMEOUT = 60
RETRY_WAITS = (2, 4, 8, 16)


class FetchError(RuntimeError):
    """取得に失敗した（リトライ後も回復しなかった）."""


@dataclass
class Response:
    url: str          # リダイレクト後の最終 URL
    body: bytes
    content_type: str
    from_cache: bool = False


def cache_path(cache_dir: Path, url: str) -> Path:
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
    name = url.rstrip("/").rsplit("/", 1)[-1] or "index"
    name = "".join(c for c in name if c.isalnum() or c in "._-")[:60]
    return cache_dir / f"{digest}_{name or 'index'}"


def fetch(
    url: str,
    *,
    cache_dir: Path | None = None,
    timeout: int = DEFAULT_TIMEOUT,
    sleep: float = 1.0,
    refresh: bool = False,
) -> Response:
    """URL を取得する。cache_dir を渡すと取得済みファイルを再利用する."""
    cached = cache_path(cache_dir, url) if cache_dir else None
    if cached and cached.exists() and not refresh:
        return Response(url=url, body=cached.read_bytes(), content_type="", from_cache=True)

    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    last_error: Exception | None = None
    for attempt, wait in enumerate((0, *RETRY_WAITS)):
        if wait:
            time.sleep(wait)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read()
                content_type = response.headers.get("Content-Type", "")
                final_url = response.geturl()
            break
        except urllib.error.HTTPError as exc:
            # 4xx はリトライしても回復しないので即座に諦める（403/407 はプロキシの遮断）。
            if 400 <= exc.code < 500:
                raise FetchError(f"{url}: HTTP {exc.code} {exc.reason}") from exc
            last_error = exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            # プロキシによるポリシー遮断（403/407）はリトライしても回復しない。
            if _is_proxy_denial(exc):
                raise FetchError(f"{url}: プロキシに遮断されました ({exc})") from exc
            last_error = exc
        if attempt == len(RETRY_WAITS):
            raise FetchError(f"{url}: {last_error}") from last_error
    else:  # pragma: no cover - ループは必ず break か raise で抜ける
        raise FetchError(f"{url}: {last_error}")

    if cached:
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(body)
    if sleep:
        time.sleep(sleep)  # 相手サーバへの負荷を抑える
    return Response(url=final_url, body=body, content_type=content_type)


def _is_proxy_denial(exc: Exception) -> bool:
    message = str(exc)
    return "Tunnel connection failed" in message and ("403" in message or "407" in message)


def decode(body: bytes) -> str:
    """日本の公的データでよく使われる文字コードを順に試してデコードする."""
    for encoding in ("utf-8-sig", "cp932", "utf-8", "euc-jp", "iso2022_jp"):
        try:
            return body.decode(encoding)
        except UnicodeDecodeError:
            continue
    return body.decode("cp932", errors="replace")
