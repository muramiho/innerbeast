# 有料老人ホーム リスト収集ツール

公的オープンデータ（厚生労働省「介護サービス情報公表システム」および自治体公表の有料老人ホーム一覧）から、**有料老人ホーム（介護付／住宅型／健康型）の一覧**を収集し、CSV・JSON に正規化するツール。依存ライブラリなし、Python 3.10 以上の標準ライブラリのみで動く。

出典と類型の定義は [docs/sources.md](docs/sources.md) を参照。

## 使い方

```bash
# 1. 取得元に到達できるか確認する（egress 制限の切り分け）
PYTHONPATH=src python3 -m yuryo check

# 2. 通しで実行（データファイルの URL 探索 → ダウンロード → 正規化）
PYTHONPATH=src python3 -m yuryo run

# 都道府県を絞る場合
PYTHONPATH=src python3 -m yuryo run --prefecture 東京都 神奈川県
```

段階ごとに実行することもできる。

| コマンド | 内容 | 出力先 |
| --- | --- | --- |
| `check` | 起点 URL への到達性を確認 | 標準出力 |
| `discover` | 公開ページを辿ってデータファイルの URL を集める | `data/raw/sources.json` |
| `fetch` | 集めた URL をダウンロード | `data/raw/files/` |
| `build` | ダウンロード済みファイルを正規化して出力 | `data/processed/` |
| `run` | discover → fetch → build を通しで実行 | 同上 |

主なオプション: `--prefecture`（対象都道府県）、`--sleep`（リクエスト間隔、既定 1.0 秒）、`--refresh`（キャッシュ無視）、`--max-depth` / `--max-pages`（クロール範囲）、`--all-links`（キーワードで絞らない）。

## 出力

`data/processed/` に次の3つを出力する。

- `yuryo_rojin_home.csv` — Excel でそのまま開ける UTF-8 BOM 付き CSV
- `yuryo_rojin_home.json` — 同じ内容の JSON
- `summary.json` — 総件数、都道府県別件数、類型別件数

列は以下のとおり。

| 列 | 内容 |
| --- | --- |
| `jigyosho_no` | 事業所番号（数字のみ。無い場合は空） |
| `name` / `kana` | 施設名 / 施設名かな |
| `home_type` | 介護付 / 住宅型 / 健康型 / 不明 |
| `service_name` | 元データ上のサービス種別名 |
| `postal_code` / `prefecture` / `city` / `address` | 所在地（住所からの補完あり） |
| `tel` / `fax` / `url` | 連絡先 |
| `operator` / `capacity` / `opened_on` | 事業者名 / 定員 / 開設年月日 |
| `latitude` / `longitude` | 位置情報（元データにある場合） |
| `source` / `retrieved_at` | 取得元ファイル・URL / 取得日 |

重複は事業所番号（無ければ施設名＋住所）で除き、情報量の多い行を残す。

## 設計メモ

- 自治体ごとに列名・文字コード・ファイル形式が揺れるため、**列名は部分一致で正規化**し、文字コードは UTF-8 / CP932 / EUC-JP を順に試す。CSV・TSV・ZIP・XLSX を読める（XLSX は標準ライブラリだけで最小限のパースを行う）。
- 表の先頭にタイトル行が入っている公的ファイルが多いため、**最も列名らしい行を見出しとして自動選択**する。
- ダウンロード URL はハードコードせず、公開ページのリンクを辿って探索する（URL 変更に強くするため）。
- 有料老人ホーム以外の事業所（通所介護など）は「有料老人ホーム」「特定施設入居者生活介護」のキーワードで除外する。

## テスト

```bash
python3 -m unittest discover -s tests
```

## 制約

- 実行環境から `www.mhlw.go.jp` などへ HTTPS で到達できる必要がある。到達できない環境では `check` が `BLOCKED` を返すので、環境のネットワーク許可リストに [docs/sources.md](docs/sources.md) 記載のホストを追加すること。
- 住宅型・健康型を全国分そろえるには、自治体が個別に公表する一覧（Excel/PDF）が必要になる。PDF のみで公表している自治体の分は本ツールでは取得できない。
