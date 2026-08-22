"""標準ライブラリのみで動くテスト:  python3 -m unittest discover -s tests"""

from __future__ import annotations

import io
import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from yuryo import parse, schema  # noqa: E402
from yuryo.cli import main  # noqa: E402
from yuryo.discover import extract_links  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"


def make_xlsx(rows: list[list[str]]) -> bytes:
    """テスト用に最小構成の xlsx（インライン文字列）を組み立てる."""
    sheet_rows = "".join(
        "<row>" + "".join(f'<c t="inlineStr"><is><t>{escape(cell)}</t></is></c>' for cell in row) + "</row>"
        for row in rows
    )
    sheet = (
        '<?xml version="1.0"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{sheet_rows}</sheetData></worksheet>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("xl/worksheets/sheet1.xml", sheet)
    return buffer.getvalue()


class SchemaTest(unittest.TestCase):
    def test_header_mapping_handles_variants(self) -> None:
        self.assertEqual(schema.match_field("事業所名"), "name")
        self.assertEqual(schema.match_field("施設の名称"), "name")
        self.assertEqual(schema.match_field("事業所名カナ"), "kana")
        self.assertEqual(schema.match_field("ＵＲＬ"), "url")
        self.assertIsNone(schema.match_field("備考"))

    def test_kana_column_does_not_shadow_name(self) -> None:
        # 「事業所名カナ」は name ではなく kana に割り当てられる
        self.assertNotEqual(schema.match_field("事業所名カナ"), "name")

    def test_classify_home_type(self) -> None:
        self.assertEqual(schema.classify_home_type("特定施設入居者生活介護"), schema.TYPE_CARE)
        self.assertEqual(schema.classify_home_type("住宅型有料老人ホーム"), schema.TYPE_RESIDENTIAL)
        self.assertEqual(schema.classify_home_type("健康型有料老人ホーム"), schema.TYPE_HEALTH)
        self.assertEqual(schema.classify_home_type("養護老人ホーム"), schema.TYPE_UNKNOWN)

    def test_looks_like_yuryo_home(self) -> None:
        self.assertTrue(schema.looks_like_yuryo_home("サンプル", "住宅型有料老人ホーム"))
        self.assertFalse(schema.looks_like_yuryo_home("デイサービスあおぞら", "通所介護"))


class ParseTest(unittest.TestCase):
    def setUp(self) -> None:
        text = (FIXTURES / "tokyo_sample.csv").read_text(encoding="utf-8")
        self.rows = parse.sniff_rows(text)

    def test_header_row_is_found_below_title_row(self) -> None:
        self.assertEqual(parse.find_header(self.rows), 1)

    def test_only_yuryo_homes_are_kept(self) -> None:
        facilities = parse.build_facilities(self.rows, source="fixture", retrieved_at="2026-08-22")
        names = [f.name for f in facilities]
        self.assertIn("サンプルホーム新宿", names)
        self.assertNotIn("デイサービスあおぞら", names)

    def test_fields_are_normalized(self) -> None:
        facilities = parse.dedupe(
            parse.build_facilities(self.rows, source="fixture", retrieved_at="2026-08-22")
        )
        by_name = {f.name: f for f in facilities}
        shinjuku = by_name["サンプルホーム新宿"]
        self.assertEqual(shinjuku.home_type, schema.TYPE_RESIDENTIAL)
        self.assertEqual(shinjuku.prefecture, "東京都")
        self.assertEqual(shinjuku.city, "新宿区")
        self.assertEqual(shinjuku.postal_code, "160-0023")
        self.assertEqual(shinjuku.capacity, "50")
        self.assertEqual(shinjuku.retrieved_at, "2026-08-22")

    def test_duplicates_are_merged_keeping_the_richer_row(self) -> None:
        facilities = parse.dedupe(
            parse.build_facilities(self.rows, source="fixture", retrieved_at="2026-08-22")
        )
        shibuya = [f for f in facilities if f.jigyosho_no == "1370100002"]
        self.assertEqual(len(shibuya), 1)
        self.assertEqual(shibuya[0].operator, "医療法人ヴィラ")

    def test_split_address(self) -> None:
        self.assertEqual(parse.split_address("北海道札幌市中央区北1条1-1"), ("北海道", "札幌市"))
        self.assertEqual(parse.split_address("大阪府大阪市北区梅田1-1"), ("大阪府", "大阪市"))
        self.assertEqual(parse.split_address("不明"), ("", ""))

    def test_reads_zip_and_xlsx(self) -> None:
        xlsx = make_xlsx(
            [
                ["事業所番号", "施設の名称", "サービス種別", "所在地"],
                ["4170100001", "みどりの丘", "介護付有料老人ホーム", "北海道札幌市中央区北1条1-1"],
            ]
        )
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("hokkaido.xlsx", xlsx)
        extracted = parse.rows_from_bytes(buffer.getvalue(), "hokkaido.zip")
        facilities = [
            f
            for _, rows in extracted
            for f in parse.build_facilities(rows, source="zip", retrieved_at="2026-08-22")
        ]
        self.assertEqual(len(facilities), 1)
        self.assertEqual(facilities[0].prefecture, "北海道")
        self.assertEqual(facilities[0].home_type, schema.TYPE_CARE)

    def test_cp932_csv_is_decoded(self) -> None:
        text = "事業所名,サービスの種類,所在地\nはなの家,住宅型有料老人ホーム,京都府京都市北区1-1\n"
        rows = parse.sniff_rows(parse.decode(text.encode("cp932")))
        facilities = parse.build_facilities(rows, source="cp932", retrieved_at="2026-08-22")
        self.assertEqual(facilities[0].name, "はなの家")
        self.assertEqual(facilities[0].prefecture, "京都府")


class DiscoverTest(unittest.TestCase):
    def test_data_links_are_detected_and_filtered(self) -> None:
        html = (
            '<a href="/content/a.csv">有料老人ホーム一覧（東京都）</a>'
            '<a href="/content/b.csv">保育所一覧</a>'
            '<a href="page.html">関連ページ</a>'
        )
        links = extract_links(html, "https://www.mhlw.go.jp/stf/index.html")
        data = [l for l in links if l.is_data_file and l.matches_keywords()]
        self.assertEqual([l.url for l in data], ["https://www.mhlw.go.jp/content/a.csv"])
        self.assertEqual(data[0].prefecture, "東京都")


class CliTest(unittest.TestCase):
    def test_build_writes_csv_json_and_summary(self) -> None:
        with TemporaryDirectory() as tmp:
            raw = Path(tmp) / "raw"
            files = raw / "files"
            files.mkdir(parents=True)
            (files / "tokyo.csv").write_bytes((FIXTURES / "tokyo_sample.csv").read_bytes())
            out = Path(tmp) / "processed"
            code = main(["--raw", str(raw), "--out", str(out), "build"])
            self.assertEqual(code, 0)
            csv_text = (out / "yuryo_rojin_home.csv").read_text(encoding="utf-8-sig")
            self.assertIn("サンプルホーム新宿", csv_text)
            self.assertNotIn("デイサービスあおぞら", csv_text)
            self.assertTrue((out / "yuryo_rojin_home.json").exists())
            self.assertIn('"total": 2', (out / "summary.json").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
