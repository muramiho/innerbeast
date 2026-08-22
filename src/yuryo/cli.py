"""コマンドラインインターフェース.

  python -m yuryo check                  # 取得元ドメインに到達できるか確認
  python -m yuryo discover               # データファイルの URL を探す
  python -m yuryo fetch                  # 見つけた URL を data/raw に保存
  python -m yuryo build                  # data/raw を正規化して data/processed に出力
  python -m yuryo run                    # discover → fetch → build を通しで実行
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

from .discover import ALLOWED_HOSTS, SEED_URLS, discover
from .http import FetchError, fetch
from .parse import dedupe, load_dir
from .schema import COLUMNS, Facility

DEFAULT_RAW = Path("data/raw")
DEFAULT_PROCESSED = Path("data/processed")
SOURCES_FILE = "sources.json"


def cmd_check(args: argparse.Namespace) -> int:
    """取得元ホストに到達できるかを確認する（egress 遮断の切り分け用）."""
    failed = 0
    for url in SEED_URLS:
        try:
            fetch(url, sleep=0)
            print(f"OK       {url}")
        except FetchError as exc:
            failed += 1
            print(f"BLOCKED  {exc}")
    if failed:
        print(
            "\n到達できないホストがあります。実行環境のネットワーク許可リストに\n  "
            + "\n  ".join(ALLOWED_HOSTS)
            + "\nを追加してください。",
            file=sys.stderr,
        )
    return 1 if failed else 0


def cmd_discover(args: argparse.Namespace) -> int:
    result = discover(
        cache_dir=args.raw / "pages",
        max_depth=args.max_depth,
        max_pages=args.max_pages,
        keywords_only=not args.all_links,
        sleep=args.sleep,
    )
    args.raw.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": date.today().isoformat(),
        "visited": result.visited,
        "errors": result.errors,
        "files": [{"url": link.url, "text": link.text, "prefecture": link.prefecture} for link in result.data_links],
    }
    path = args.raw / SOURCES_FILE
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"訪問 {len(result.visited)} ページ / データファイル {len(result.data_links)} 件 -> {path}")
    for error in result.errors:
        print(f"  ! {error}", file=sys.stderr)
    return 0 if result.data_links else 1


def cmd_fetch(args: argparse.Namespace) -> int:
    path = args.raw / SOURCES_FILE
    if not path.exists():
        print(f"{path} がありません。先に discover を実行してください。", file=sys.stderr)
        return 1
    payload = json.loads(path.read_text(encoding="utf-8"))
    files = payload["files"]
    if args.prefecture:
        files = [f for f in files if not f["prefecture"] or f["prefecture"] in args.prefecture]

    out_dir = args.raw / "files"
    out_dir.mkdir(parents=True, exist_ok=True)
    ok = 0
    for entry in files:
        url = entry["url"]
        name = url.rsplit("/", 1)[-1] or "download"
        target = out_dir / name
        if target.exists() and not args.refresh:
            ok += 1
            continue
        try:
            response = fetch(url, sleep=args.sleep)
        except FetchError as exc:
            print(f"  ! {exc}", file=sys.stderr)
            continue
        target.write_bytes(response.body)
        ok += 1
        print(f"取得 {name} ({len(response.body):,} bytes)")
    print(f"{ok}/{len(files)} 件を {out_dir} に保存しました")
    return 0 if ok else 1


def write_outputs(facilities: list[Facility], out_dir: Path) -> dict[str, int]:
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "yuryo_rojin_home.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        for facility in facilities:
            writer.writerow(facility.to_row())

    json_path = out_dir / "yuryo_rojin_home.json"
    json_path.write_text(
        json.dumps([f.to_row() for f in facilities], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    by_prefecture = Counter(f.prefecture or "不明" for f in facilities)
    by_type = Counter(f.home_type for f in facilities)
    summary = {
        "generated_at": date.today().isoformat(),
        "total": len(facilities),
        "by_prefecture": dict(sorted(by_prefecture.items())),
        "by_home_type": dict(by_type),
    }
    (out_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return by_prefecture


def cmd_build(args: argparse.Namespace) -> int:
    source_dir = args.raw / "files"
    if not source_dir.exists():
        print(f"{source_dir} がありません。先に fetch を実行してください。", file=sys.stderr)
        return 1
    facilities = dedupe(load_dir(source_dir))
    if args.prefecture:
        facilities = [f for f in facilities if f.prefecture in args.prefecture]
    by_prefecture = write_outputs(facilities, args.out)
    print(f"有料老人ホーム {len(facilities):,} 件を {args.out} に出力しました")
    for prefecture, count in sorted(by_prefecture.items()):
        print(f"  {prefecture}: {count:,}")
    return 0 if facilities else 1


def cmd_run(args: argparse.Namespace) -> int:
    for step in (cmd_discover, cmd_fetch, cmd_build):
        code = step(args)
        if code:
            return code
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="yuryo", description="有料老人ホームの一覧を収集する")
    parser.add_argument("--raw", type=Path, default=DEFAULT_RAW, help="ダウンロード先 (既定: data/raw)")
    parser.add_argument("--out", type=Path, default=DEFAULT_PROCESSED, help="出力先 (既定: data/processed)")
    parser.add_argument("--sleep", type=float, default=1.0, help="リクエスト間隔の秒数 (既定: 1.0)")
    parser.add_argument("--prefecture", nargs="*", default=None, help="対象の都道府県（省略時は全国）")
    parser.add_argument("--refresh", action="store_true", help="キャッシュを無視して取得し直す")
    parser.add_argument("--max-depth", type=int, default=2, help="discover のクロール深さ")
    parser.add_argument("--max-pages", type=int, default=60, help="discover の最大ページ数")
    parser.add_argument("--all-links", action="store_true", help="キーワードで絞らず全データリンクを拾う")

    sub = parser.add_subparsers(dest="command", required=True)
    for name, func, help_text in (
        ("check", cmd_check, "取得元に到達できるか確認する"),
        ("discover", cmd_discover, "データファイルの URL を探す"),
        ("fetch", cmd_fetch, "データファイルをダウンロードする"),
        ("build", cmd_build, "ダウンロード済みデータを正規化して出力する"),
        ("run", cmd_run, "discover → fetch → build を通しで実行する"),
    ):
        sub.add_parser(name, help=help_text).set_defaults(func=func)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
