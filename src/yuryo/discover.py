"""公開ページを辿って、有料老人ホーム関連のデータファイルの URL を集める."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlparse

from .http import FetchError, decode, fetch
from .schema import FACILITY_KEYWORDS

DATA_SUFFIXES = (".csv", ".zip", ".xlsx", ".xls")

# 収集の起点。いずれも公的機関が公開しているページ。
SEED_URLS = (
    # 介護サービス情報公表システムのオープンデータ（全国・サービス種別ごとの CSV）
    "https://www.mhlw.go.jp/stf/kaigo-kouhyou_opendata.html",
    # 有料老人ホームに関する情報（自治体別の一覧へのリンク集）
    "https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/hukushi_kaigo/kaigo_koureisha/yuuryou/index.html",
)

# 辿ってよいホスト。ここに無いホストへのリンクは取得しない。
ALLOWED_HOSTS = (
    "www.mhlw.go.jp",
    "www.kaigokensaku.mhlw.go.jp",
    "kaigokensaku.mhlw.go.jp",
)

PREFECTURES = (
    "北海道", "青森県", "岩手県", "宮城県", "秋田県", "山形県", "福島県",
    "茨城県", "栃木県", "群馬県", "埼玉県", "千葉県", "東京都", "神奈川県",
    "新潟県", "富山県", "石川県", "福井県", "山梨県", "長野県", "岐阜県",
    "静岡県", "愛知県", "三重県", "滋賀県", "京都府", "大阪府", "兵庫県",
    "奈良県", "和歌山県", "鳥取県", "島根県", "岡山県", "広島県", "山口県",
    "徳島県", "香川県", "愛媛県", "高知県", "福岡県", "佐賀県", "長崎県",
    "熊本県", "大分県", "宮崎県", "鹿児島県", "沖縄県",
)


@dataclass
class Link:
    url: str
    text: str

    @property
    def is_data_file(self) -> bool:
        path = urlparse(self.url).path.lower()
        return path.endswith(DATA_SUFFIXES)

    @property
    def prefecture(self) -> str:
        for name in PREFECTURES:
            if name in self.text:
                return name
            # 「東京」のように「都県府」が省略された表記も拾う
            if name[:-1] in self.text and len(name[:-1]) >= 2:
                return name
        return ""

    def matches_keywords(self) -> bool:
        return any(keyword in self.text for keyword in FACILITY_KEYWORDS)


class _LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[Link] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a":
            return
        href = dict(attrs).get("href")
        if href:
            self._href = href
            self._text = []

    def handle_data(self, data: str) -> None:
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._href is not None:
            text = re.sub(r"\s+", " ", "".join(self._text)).strip()
            self.links.append(Link(url=self._href, text=text))
            self._href = None
            self._text = []


def extract_links(html: str, base_url: str) -> list[Link]:
    """HTML から <a href> を抜き出し、絶対 URL に直して返す."""
    parser = _LinkParser()
    parser.feed(html)
    links: list[Link] = []
    seen: set[str] = set()
    for link in parser.links:
        href = link.url.strip()
        if not href or href.startswith(("javascript:", "mailto:", "tel:", "#")):
            continue
        absolute, _ = urldefrag(urljoin(base_url, href))
        if absolute in seen:
            continue
        seen.add(absolute)
        links.append(Link(url=absolute, text=link.text))
    return links


def is_allowed(url: str) -> bool:
    return urlparse(url).hostname in ALLOWED_HOSTS


@dataclass
class Discovery:
    """クロール結果."""

    data_links: list[Link] = field(default_factory=list)
    visited: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def discover(
    seeds: tuple[str, ...] = SEED_URLS,
    *,
    cache_dir: Path | None = None,
    max_depth: int = 2,
    max_pages: int = 60,
    keywords_only: bool = True,
    sleep: float = 1.0,
) -> Discovery:
    """起点ページから幅優先でリンクを辿り、データファイルの URL を集める."""
    result = Discovery()
    queue: list[tuple[str, int]] = [(url, 0) for url in seeds]
    seen_pages: set[str] = set(seeds)
    seen_files: set[str] = set()

    while queue and len(result.visited) < max_pages:
        url, depth = queue.pop(0)
        try:
            response = fetch(url, cache_dir=cache_dir, sleep=sleep)
        except FetchError as exc:
            result.errors.append(str(exc))
            continue
        result.visited.append(url)

        for link in extract_links(decode(response.body), response.url):
            if link.is_data_file:
                if link.url in seen_files or not is_allowed(link.url):
                    continue
                if keywords_only and not link.matches_keywords():
                    continue
                seen_files.add(link.url)
                result.data_links.append(link)
            elif depth < max_depth and is_allowed(link.url) and link.url not in seen_pages:
                # 関係のないページまで辿らないよう、キーワードを含むリンクだけ進む
                if keywords_only and not (link.matches_keywords() or "オープンデータ" in link.text):
                    continue
                seen_pages.add(link.url)
                queue.append((link.url, depth + 1))

    return result
