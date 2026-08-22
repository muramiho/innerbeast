# 有料老人ホームのデータ出典

「有料老人ホーム」は老人福祉法第29条に基づく施設で、次の3類型がある。

| 類型 | 内容 | 介護保険上の位置づけ |
| --- | --- | --- |
| 介護付 | 介護サービスをホームの職員が提供する | 特定施設入居者生活介護（または地域密着型特定施設入居者生活介護）の指定を受けている |
| 住宅型 | 介護が必要になったら外部の在宅サービスを利用する | 指定なし |
| 健康型 | 介護が必要になったら退去する | 指定なし |

そのため「介護付」だけなら介護保険の事業所データで網羅できるが、**住宅型・健康型を含めた全数は自治体（都道府県・指定都市・中核市）が公表する有料老人ホーム一覧が一次情報**になる。本ツールは両方を収集対象にしている。

## 一次情報

| 出典 | URL | 内容 |
| --- | --- | --- |
| 厚生労働省 介護サービス情報公表システム オープンデータ | https://www.mhlw.go.jp/stf/kaigo-kouhyou_opendata.html | 全国の介護サービス事業所を CSV で公開。特定施設入居者生活介護＝介護付有料老人ホームを含む |
| 介護サービス情報公表システム（検索サイト） | https://www.kaigokensaku.mhlw.go.jp/ | 上記の検索フロントエンド。有料老人ホーム情報も掲載 |
| 厚生労働省 有料老人ホーム関連ページ | https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/hukushi_kaigo/kaigo_koureisha/yuuryou/index.html | 制度概要と、自治体別の有料老人ホーム一覧へのリンク |

`python -m yuryo check` は上記の起点 URL に実際に到達できるかを確認する。到達できない場合は URL 変更かネットワーク遮断のいずれかなので、まず check の結果を見ること。

## 参考（二次情報・地域限定）

| 出典 | URL | 備考 |
| --- | --- | --- |
| 北海道オープンデータポータル | https://www.harp.lg.jp/opendata/dataset/1739.html | 厚労省データに緯度経度を付与した北海道分 |
| 関西広域連合 オープンデータ | https://www.kouiki-kansai.jp/koikirengo/jisijimu/digitalgateway/opendeta_catalog/kaigo_servic_jigyousha/index.html | 厚労省データを府県・市単位に整理 |
| とうきょう福祉ナビゲーション | https://www.fukunavi.or.jp/fukunavi/kohyo/index.html | 東京都の公表情報 |
| 大阪府 介護保険事業所台帳 | https://www.pref.osaka.lg.jp/o090100/jigyoshido/kaigo/data.html | 大阪府の事業所台帳 CSV |

## 実行環境に必要なネットワーク許可

この収集ツールは次のホストへの HTTPS アクセスが必要。egress が制限された環境（Claude Code の web セッションなど）では、環境のネットワークポリシーに追加すること。参考: https://code.claude.com/docs/en/claude-code-on-the-web

```
www.mhlw.go.jp
www.kaigokensaku.mhlw.go.jp
kaigokensaku.mhlw.go.jp
```

地域限定の参考データも使う場合は、上表のホスト（`www.harp.lg.jp` など）も追加する。

## 利用上の注意

- 各データはそれぞれの利用規約に従うこと（厚労省サイトのコンテンツは原則として出典を表示すれば利用可）。
- 施設の開設・廃止は頻繁にあるため、出力には取得日（`retrieved_at`）と取得元（`source`）を必ず残している。
- 取得時はサーバ負荷を避けるため既定で 1 秒間隔（`--sleep` で調整可）。
