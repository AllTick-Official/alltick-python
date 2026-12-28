<p align="center">
  <a href="https://alltick.co/"><img alt="AllTick" src="https://alltick.co/images/logo.png" height="32"></a>
</p>

<p align="center">
  <img alt="Python 3.10 以上" src="https://img.shields.io/badge/Python-3.10%2B-2563EB?style=flat-square">
  <a href="https://github.com/AllTick-Official/alltick-python/blob/main/LICENSE"><img alt="MIT ライセンス" src="https://img.shields.io/badge/License-MIT-475569?style=flat-square"></a>
  <img alt="読み取り専用" src="https://img.shields.io/badge/Mode-Read--Only-2563EB?style=flat-square">
</p>

<p align="center">
  <a href="https://github.com/AllTick-Official/alltick-python/blob/main/README.md">English</a> · <a href="https://github.com/AllTick-Official/alltick-python/blob/main/README.zh-CN.md">简体中文</a> · <strong>日本語</strong>
</p>

# AllTick Python SDK

`AllTick-Real-time-Market-Data-API` は、AllTick の市場データを取得するための公式 Python SDK です。Python アプリやノートブック、分析用スクリプトから、REST v1 で直近の約定、ローソク足、板情報、銘柄情報、売買停止・再開情報を取得できます。WebSocket では約定や板の更新を短時間サンプリングできます。読み取り専用のため、発注や口座の変更はできません。

[無料の API キーを取得](https://alltick.co/register) · [API ドキュメント（英語）](https://alltick.co/apis/en) · [ソースコード](https://github.com/AllTick-Official/alltick-python)

## 公式ツールの選び方

| ツール | インストール・実行方法 | 用途 |
| --- | --- | --- |
| Python SDK（本 SDK） | `pip install AllTick-Real-time-Market-Data-API` | Python アプリ、Jupyter、Colab、クオンツ分析 |
| `alltick-mcp-server`（npm） | `npx -y alltick-mcp-server` | Cursor や Claude Code などの MCP クライアントからのデータ取得 |
| `alltick-market-data`（Agent Skill） | `npx skills add AllTick-Official/alltick-ai --skill alltick-market-data` | コーディングエージェントによるコード生成とオフライン検証 |

後者の 2 つは Python パッケージではないため、pip ではインストールできません。

## 対応市場

| 資産 | 銘柄コードの例 | ゲートウェイ |
| --- | --- | --- |
| 株式 | `AAPL.US`、`700.HK`、`600519.SH` | `/quote-stock-b-api` |
| 外国為替 | `EURUSD` | `/quote-b-api` |
| 暗号資産 | `BTCUSDT` | `/quote-b-api` |
| コモディティ | `GOLD`、`Silver` | `/quote-b-api` |
| 指数 | 現物指数 `.SPX.US`、`HSI.HK`、指数 CFD `US500`、`US30` | 現物指数は株式用、CFD はそれ以外のゲートウェイ |

各市場で直近の約定、ローソク足、板情報と WebSocket 配信に対応しています。リクエストや購読 1 回につき指定できるのは 1～20 銘柄です。REST では複数市場の銘柄をゲートウェイごとに振り分け、入力順に結果を返します。ローソク足の一括取得では銘柄コードと時間足の両方を照合します。WebSocket は 1 接続につき 1 ゲートウェイです。

株式用ゲートウェイで `2h` または `4h` を指定すると、送信前にエラーになります。`SPX500` は銘柄を特定できないため `AmbiguousSymbolError` になります。[公式サイト](https://alltick.co/llms.txt)の遅延や稼働率はサービスの指標であり、SDK の性能を保証するものではありません。

## インストール

Python 3.10 以上が必要です。新旧のパッケージはどちらも `alltick` モジュールと CLI を提供します。旧パッケージ `alltick` をお使いの場合は、新しい仮想環境を作成するか、先に `python -m pip uninstall alltick` を実行してください。

[PyPI](https://pypi.org/project/alltick-real-time-market-data-api/) からインストールします。

```sh
python -m pip install AllTick-Real-time-Market-Data-API
alltick doctor
alltick resolve Apple 腾讯 EUR/USD
```

pandas を使う場合は `python -m pip install "AllTick-Real-time-Market-Data-API[pandas]"` を実行します。ソースからインストールする場合は、リポジトリのルートで `python -m pip install .` を実行してください。

## クイックスタート

環境変数 `ALLTICK_API_KEY` に API キーを設定してください。未設定の場合は `ALLTICK_API_TOKEN` を参照します。ソースコードやノートブックにキーを直接書き込まないでください。

```python
from alltick import AllTickClient

with AllTickClient() as client:
    for quote in client.quote(["AAPL.US", "700.HK"]):
        print(quote.symbol, quote.price)
```

以下の例は、上の `with` ブロック内で実行します。複数市場の約定、過去のローソク足、複数銘柄のローソク足、板情報、銘柄情報、売買停止・再開情報を順に取得します。

```python
quotes = client.quote(["AAPL.US", "EURUSD"])
bars = client.kline("AAPL.US", interval="1d", limit=120)
print(bars.to_pandas().tail())
client.batch_kline(["AAPL.US", "EURUSD"], interval="1d")
client.depth(["AAPL.US"])
client.stock_info(["700.HK"])
client.trading_status("nasdaq", page=1, size=10)
```

`to_pandas()` には pandas が必要です。時間足は `1m`、`5m`、`15m`、`30m`、`1h`、`2h`、`4h`、`1d`、`1w`、`1M` です。`1m` は 1 分足、`1M` は月足です。1 回に最大 500 本を取得できます。`end=0` で直近の足を取得します。最新の足はまだ確定していない場合があります。一括取得では銘柄と時間足の組み合わせごとに直近 2 本をリクエストします。

### WebSocket でのサンプリング

```python
from alltick import AllTickClient, Quote

with AllTickClient() as client:
    with client.stream("BTCUSDT", channel="trade", max_events=5) as events:
        for event in events:
            if isinstance(event.data, Quote):
                print(event.symbol, event.data.price, event.data.tick_time)
```

板情報には `channel="depth"` を指定します。購読を変更するたびに、そのチャンネルの銘柄リスト全体が置き換わります。SDK は 10 秒ごとにハートビートを送信し、応答を確認します。正常終了時は購読解除の応答を最大 1 秒待ち、タイムアウトまたは拒否の場合は `AllTickWebSocketError` を送出します。接続 URL にはキーが含まれるため、ログに残さないでください。

## コマンドライン

```sh
alltick doctor
alltick resolve "Apple" "腾讯" "EUR/USD"
alltick quote AAPL.US 700.HK
```

`doctor` と `resolve` はキー不要でオフラインでも使えます。銘柄が曖昧な場合、`resolve` はゼロ以外の終了コードを返します。キーがない場合、`quote` は設定方法を表示し、終了コード 2 を返します。`resolve` または `quote` に `--json` を付けると、解決した銘柄情報または約定データを配列で出力します。十進数は文字列として出力されます。

## エラー、精度、リクエスト間隔

- HTTP 400 の場合もゲートウェイの応答コードを先に確認します。たとえば `AllTickAPIError` には `http_status=400` と `ret=600` が同時に入ります。売買停止情報では `success is True` を確認し、`trace` がない場合も処理します。
- 価格、出来高、売買代金には `Decimal` を使います。`0` と `"0"` は有効な値です。`.raw` にデコード後のレコードを保持します。`Quote.to_float()` は価格を、`KlineBar.to_float()` は各項目の辞書を返します。浮動小数点数への変換には `to_pandas(dtype="float64")` を使います。
- 無効な銘柄や権限のない銘柄（`600`、`604`）があると、既定では一括リクエスト全体が失敗します。`isolate_invalid=True` で該当グループを個別に再試行します。失敗や欠損は `meta.partial_errors` と `meta.missing` で確認できます。認証やレート制限のエラーはそのまま送出されます。
- 同一プロセス、同一キーでの通常の REST 呼び出しは既定で 1.1 秒間隔です。売買停止情報は `sse`、`nyse`、`nasdaq` 合計で 60 秒に 1 回です。制限中は `LocalRateLimitError` の `retry_after` で残り時間を確認するか、`wait=True` で待機します。WebSocket の接続と購読は 3 秒以上の間隔を空け、`606` で直ちに停止します。
- 通信エラーと一時的な `500/503` は回数を制限して再試行します。`429/605` の再試行は最大 1 回です。再試行にも同じ間隔が適用されます。既定の接続は HTTPS と WSS を使い、HTTP リダイレクトには従いません。

## よくある質問

**米国株と暗号資産を同時に取得できますか？** REST では `client.quote(["AAPL.US", "BTCUSDT"])` を使えます。WebSocket では別々に接続します。

**S&P 500 の現物指数と CFD はどう区別しますか？** 現物指数には `.SPX.US`、CFD には `US500` を指定します。

**株式で 2 時間足を指定できないのはなぜですか？** 株式用ゲートウェイが対応していないためです。`1h` または `1d` を指定してください。外国為替などの別ゲートウェイでは `2h` と `4h` を使えます。

**API キーはどこで取得できますか？** [AllTick に登録](https://alltick.co/register)して取得します。キーがないと `MissingAPIKeyError` になります。設定状況は `alltick doctor` で確認できます。

## 制限事項

`0.1.1` はベータ版です。CPython 3.10～3.14 でテスト済みです。同期呼び出しのみに対応します。WebSocket は短時間のサンプリング用で、自動再接続、購読の復元、欠損データの補完は行いません。ローソク足の自動ページ送りはなく、`adjust_type=0` のみに対応します。タイムスタンプは単位を推測せず、API の値をそのまま返します。SDK は独自のテレメトリを送信しません。

## ライセンスとデータ利用条件

[MIT ライセンス](https://github.com/AllTick-Official/alltick-python/blob/main/LICENSE) は SDK のソースコードにのみ適用されます。市場データはオープンデータではありません。利用と再配布には [AllTick 利用規約](https://alltick.co/terms) が適用されます。市場データは現状のまま提供され、投資助言や約定可能な価格を示すものではありません。取引所名や指数名は説明のために使用しており、提携や推奨を意味しません。
