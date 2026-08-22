"""ダウンロードしたファイル（CSV / ZIP / XLSX）を Facility レコードに正規化する."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from datetime import date
from pathlib import Path
from xml.etree import ElementTree

from .http import decode
from .schema import (
    Facility,
    classify_home_type,
    looks_like_yuryo_home,
    match_field,
)

_XLSX_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_POSTAL_RE = re.compile(r"\d{3}-?\d{4}")
_PREF_RE = re.compile(
    r"(北海道|東京都|(?:京都|大阪)府|(?:神奈川|和歌山|鹿児島)県|[^\s]{2,3}県)"
)


def sniff_rows(text: str) -> list[list[str]]:
    """CSV / TSV いずれでも読めるように区切り文字を推定して行を返す."""
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = "\t" if sample.count("\t") > sample.count(",") else ","
    return [row for row in csv.reader(io.StringIO(text), delimiter=delimiter) if any(c.strip() for c in row)]


def find_header(rows: list[list[str]], max_scan: int = 12) -> int:
    """タイトル行が入っていることがあるので、最も列名らしい行を見出しとして選ぶ."""
    best_index, best_score = 0, 0
    for index, row in enumerate(rows[:max_scan]):
        score = sum(1 for cell in row if match_field(cell))
        if score > best_score:
            best_index, best_score = index, score
    return best_index if best_score >= 2 else 0


def read_xlsx(data: bytes) -> list[list[str]]:
    """依存ライブラリなしで xlsx の 1 枚目のシートを読む（値のみ）."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in archive.namelist():
            root = ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
            for item in root.findall(f"{_XLSX_NS}si"):
                shared.append("".join(t.text or "" for t in item.iter(f"{_XLSX_NS}t")))
        sheets = sorted(n for n in archive.namelist() if n.startswith("xl/worksheets/sheet"))
        if not sheets:
            return []
        root = ElementTree.fromstring(archive.read(sheets[0]))

    rows: list[list[str]] = []
    for row_element in root.iter(f"{_XLSX_NS}row"):
        values: list[str] = []
        for cell in row_element.findall(f"{_XLSX_NS}c"):
            value_element = cell.find(f"{_XLSX_NS}v")
            text = value_element.text if value_element is not None else None
            if cell.get("t") == "s" and text is not None:
                index = int(text)
                text = shared[index] if index < len(shared) else ""
            elif cell.get("t") == "inlineStr":
                text = "".join(t.text or "" for t in cell.iter(f"{_XLSX_NS}t"))
            values.append((text or "").strip())
        if any(values):
            rows.append(values)
    return rows


def rows_from_bytes(data: bytes, name: str) -> list[tuple[str, list[list[str]]]]:
    """1 ファイル分のバイト列から (ファイル名, 行) の組を取り出す（ZIP は展開する）."""
    lower = name.lower()
    if lower.endswith(".zip"):
        results: list[tuple[str, list[list[str]]]] = []
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                results.extend(rows_from_bytes(archive.read(info), info.filename))
        return results
    if lower.endswith(".xlsx"):
        return [(name, read_xlsx(data))]
    if lower.endswith((".csv", ".tsv", ".txt")):
        return [(name, sniff_rows(decode(data)))]
    return []


def split_address(address: str) -> tuple[str, str]:
    """住所文字列から都道府県と市区町村を切り出す."""
    match = _PREF_RE.match(address.strip())
    if not match:
        return "", ""
    prefecture = match.group(1)
    rest = address.strip()[len(prefecture):]
    city_match = re.match(r"(.+?[市区町村])", rest)
    return prefecture, city_match.group(1) if city_match else ""


def build_facilities(
    rows: list[list[str]],
    *,
    source: str,
    retrieved_at: str | None = None,
    prefecture_hint: str = "",
) -> list[Facility]:
    """表形式の行を Facility に変換する。有料老人ホーム以外の行は捨てる."""
    if not rows:
        return []
    retrieved_at = retrieved_at or date.today().isoformat()
    header_index = find_header(rows)
    header = rows[header_index]
    mapping: dict[int, str] = {}
    for index, cell in enumerate(header):
        field_name = match_field(cell)
        if field_name and field_name not in mapping.values():
            mapping[index] = field_name
    if "name" not in mapping.values():
        return []

    facilities: list[Facility] = []
    for row in rows[header_index + 1:]:
        values = {mapping[i]: row[i].strip() for i in mapping if i < len(row)}
        name = values.get("name", "")
        if not name:
            continue
        service = values.get("service_name", "")
        if not looks_like_yuryo_home(name, service):
            continue

        facility = Facility(
            jigyosho_no=re.sub(r"\D", "", values.get("jigyosho_no", "")),
            name=name,
            kana=values.get("kana", ""),
            home_type=classify_home_type(service, name),
            service_name=service,
            postal_code=values.get("postal_code", ""),
            prefecture=values.get("prefecture", "") or prefecture_hint,
            city=values.get("city", ""),
            address=values.get("address", ""),
            tel=values.get("tel", ""),
            fax=values.get("fax", ""),
            url=values.get("url", ""),
            operator=values.get("operator", ""),
            capacity=values.get("capacity", ""),
            opened_on=values.get("opened_on", ""),
            latitude=values.get("latitude", ""),
            longitude=values.get("longitude", ""),
            source=source,
            retrieved_at=retrieved_at,
        )
        if not facility.postal_code:
            postal = _POSTAL_RE.search(facility.address)
            if postal:
                facility.postal_code = postal.group(0)
        if facility.address and (not facility.prefecture or not facility.city):
            prefecture, city = split_address(facility.address)
            facility.prefecture = facility.prefecture or prefecture
            facility.city = facility.city or city
        facilities.append(facility)
    return facilities


def dedupe(facilities: list[Facility]) -> list[Facility]:
    """事業所番号（無ければ名称＋住所）で重複を除く。情報量の多い方を残す."""
    best: dict[tuple[str, str], Facility] = {}
    for facility in facilities:
        key = facility.key()
        current = best.get(key)
        if current is None or _filled(facility) > _filled(current):
            best[key] = facility
    return sorted(best.values(), key=lambda f: (f.prefecture, f.city, f.name))


def _filled(facility: Facility) -> int:
    return sum(1 for value in facility.to_row().values() if value)


def load_dir(directory: Path, *, retrieved_at: str | None = None) -> list[Facility]:
    """ダウンロード済みディレクトリを丸ごと読み込んで正規化する."""
    facilities: list[Facility] = []
    for path in sorted(directory.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in (".csv", ".tsv", ".txt", ".zip", ".xlsx"):
            continue
        data = path.read_bytes()
        for name, rows in rows_from_bytes(data, path.name):
            facilities.extend(
                build_facilities(rows, source=f"{path.name}:{name}", retrieved_at=retrieved_at)
            )
    return facilities
