<p align="center">
  <a href="https://alltick.co/"><img alt="AllTick" src="https://alltick.co/images/logo.png" height="32"></a>
</p>

<p align="center">
  <img alt="Python 3.10 及以上" src="https://img.shields.io/badge/Python-3.10%2B-2563EB?style=flat-square">
  <a href="https://github.com/AllTick-Official/alltick-python/blob/main/LICENSE"><img alt="MIT 许可证" src="https://img.shields.io/badge/License-MIT-475569?style=flat-square"></a>
  <img alt="只读行情" src="https://img.shields.io/badge/Mode-Read--Only-2563EB?style=flat-square">
</p>

<p align="center">
  <a href="https://github.com/AllTick-Official/alltick-python/blob/main/README.md">English</a> · <strong>简体中文</strong> · <a href="https://github.com/AllTick-Official/alltick-python/blob/main/README.ja-JP.md">日本語</a>
</p>

# AllTick Python SDK

`AllTick-Real-time-Market-Data-API` 是 AllTick 官方只读行情 SDK。你可以在 Python 应用、Notebook 或量化研究脚本中，通过 REST v1 查询最新成交、K 线、盘口、股票资料和停复牌信息，也可以通过 WebSocket 短时采集逐笔成交和盘口更新。SDK 不支持下单或修改账户。

[免费申请 API Key](https://alltick.co/register) · [中文 API 文档](https://alltick.co/apis/zh) · [源代码](https://github.com/AllTick-Official/alltick-python)

## 选择适合你的工具

| 工具 | 安装或运行 | 适用场景 |
| --- | --- | --- |
| Python SDK（本项目） | `pip install AllTick-Real-time-Market-Data-API` | Python 应用、Jupyter、Colab、量化研究 |
| `alltick-mcp-server`（npm） | `npx -y alltick-mcp-server` | 在 Cursor、Claude Code 等 MCP 客户端中查询行情 |
| `alltick-market-data`（Agent Skill） | `npx skills add AllTick-Official/alltick-ai --skill alltick-market-data` | 让编程助手生成接入代码并离线检查 |

后两项不是 Python 包，请勿使用 pip 安装。

## 支持的市场

| 资产 | 代码示例 | 行情网关 |
| --- | --- | --- |
| 股票 | `AAPL.US`、`700.HK`、`600519.SH` | `/quote-stock-b-api` |
| 外汇 | `EURUSD` | `/quote-b-api` |
| 加密货币 | `BTCUSDT` | `/quote-b-api` |
| 大宗商品 | `GOLD`、`Silver` | `/quote-b-api` |
| 指数 | 现货指数 `.SPX.US`、`HSI.HK`；差价合约 `US500`、`US30` | 现货指数走股票网关，差价合约走另一网关 |

以上市场均可查询报价、K 线和盘口，也支持 WebSocket。每次请求或订阅接受 1–20 个标的。REST 跨市场请求按网关拆分，再按输入顺序返回；批量 K 线同时匹配代码和周期。每个 WebSocket 连接只能使用一个网关。

股票网关不支持 `2h` 和 `4h`，SDK 会在发请求前拒绝这两个周期。`SPX500` 含义不明确，会触发 `AmbiguousSymbolError`。[官网](https://alltick.co/llms.txt)公布的延迟及可用性指标描述的是行情服务，不是 SDK 的性能保证。

## 安装

需要 Python 3.10 或更高版本。新旧发行包都提供 `alltick` 模块和命令。如果已经安装旧包 `alltick`，请新建虚拟环境，或先运行 `python -m pip uninstall alltick` 卸载旧包。

从 [PyPI](https://pypi.org/project/alltick-real-time-market-data-api/) 安装：

```sh
python -m pip install AllTick-Real-time-Market-Data-API
alltick doctor
alltick resolve Apple 腾讯 EUR/USD
```

需要 pandas 时，运行 `python -m pip install "AllTick-Real-time-Market-Data-API[pandas]"`。从源码安装时，在仓库根目录运行 `python -m pip install .`。

## 快速开始

将密钥保存在环境变量 `ALLTICK_API_KEY` 中。未设置时，客户端会尝试读取 `ALLTICK_API_TOKEN`。不要把密钥写进源码或 Notebook。

```python
from alltick import AllTickClient

with AllTickClient() as client:
    for quote in client.quote(["AAPL.US", "700.HK"]):
        print(quote.symbol, quote.price)
```

以下示例放在上面的 `with` 代码块内运行，分别查询跨市场报价、历史 K 线、批量 K 线、盘口、股票资料和停复牌记录：

```python
quotes = client.quote(["AAPL.US", "EURUSD"])
bars = client.kline("AAPL.US", interval="1d", limit=120)
print(bars.to_pandas().tail())
client.batch_kline(["AAPL.US", "EURUSD"], interval="1d")
client.depth(["AAPL.US"])
client.stock_info(["700.HK"])
client.trading_status("nasdaq", page=1, size=10)
```

`to_pandas()` 需要安装 pandas 扩展。K 线周期包括 `1m`、`5m`、`15m`、`30m`、`1h`、`2h`、`4h`、`1d`、`1w`、`1M`。`1m` 是一分钟，`1M` 是一个月。单次最多 500 根，`end=0` 表示从最新一根开始取数。最新一根可能尚未收盘。批量查询每个标的和周期最近两根 K 线。

### WebSocket 采样

```python
from alltick import AllTickClient, Quote

with AllTickClient() as client:
    with client.stream("BTCUSDT", channel="trade", max_events=5) as events:
        for event in events:
            if isinstance(event.data, Quote):
                print(event.symbol, event.data.price, event.data.tick_time)
```

用 `channel="depth"` 采集盘口。每次订阅都会替换该频道的完整标的列表。SDK 每 10 秒发送一次心跳，并检查确认消息。正常退出时最多等待 1 秒接收退订确认，超时或被拒绝时抛出 `AllTickWebSocketError`。不要记录含密钥的连接地址。

## 命令行

```sh
alltick doctor
alltick resolve "Apple" "腾讯" "EUR/USD"
alltick quote AAPL.US 700.HK
```

`doctor` 和 `resolve` 可离线运行，无需密钥。代码有歧义时，`resolve` 返回非零退出码。缺少密钥时，`quote` 输出配置说明并以状态码 2 退出。为 `resolve` 或 `quote` 添加 `--json` 可输出解析结果或原始行情记录数组，十进制数会序列化为字符串。

## 错误、精度与限频

- 即使 HTTP 状态为 400，SDK 也会优先读取网关业务码。例如 `AllTickAPIError` 可同时包含 `http_status=400` 和 `ret=600`。停复牌接口检查 `success is True`，允许缺少 `trace`。
- 价格、成交量和成交额使用 `Decimal`，`0` 和 `"0"` 都是有效值。`.raw` 保留解码后的记录。`Quote.to_float()` 返回价格，`KlineBar.to_float()` 返回字段字典。需要浮点数时使用 `to_pandas(dtype="float64")`。
- 无效或无权限的标的（`600`、`604`）默认使批次失败。设置 `isolate_invalid=True` 可逐项重试受影响的分组。查看 `meta.partial_errors` 和 `meta.missing` 了解失败与缺失项。认证和限频错误仍会抛出。
- 同一进程、同一密钥的普通 REST 请求默认间隔 1.1 秒。三个交易所 `sse`、`nyse`、`nasdaq` 的停复牌查询共享 60 秒间隔。默认抛出 `LocalRateLimitError`，可读取 `retry_after`；传入 `wait=True` 则等待。WebSocket 连接与订阅间隔至少 3 秒，遇到 `606` 立即停止。
- 网络错误和临时 `500/503` 错误会有限次重试；`429/605` 最多重试一次。重试同样受限频约束。默认使用 HTTPS 和 WSS，HTTP 请求不跟随重定向。

## 常见问题

**能一起查美股和加密货币吗？** 可以用 `client.quote(["AAPL.US", "BTCUSDT"])`。WebSocket 则需要分别建立连接。

**如何区分标普 500 指数与差价合约？** 现货指数用 `.SPX.US`，差价合约用 `US500`。

**为什么股票不支持两小时 K 线？** 股票网关不接受该周期，请改用 `1h` 或 `1d`。外汇等其他网关的标的可用 `2h` 和 `4h`。

**从哪里获取密钥？** [注册 AllTick](https://alltick.co/register) 后申请。缺少密钥会触发 `MissingAPIKeyError`，可用 `alltick doctor` 离线检查配置。

## 版本限制

`0.1.1` 为 Beta 版，已在 CPython 3.10 至 3.14 上测试。仅支持同步调用。WebSocket 用于短时采样，不自动重连、恢复订阅或补齐缺口。K 线不会自动翻页，仅支持 `adjust_type=0`。时间戳按接口原样返回，不猜测单位。SDK 不主动发送遥测数据。

## 许可证与数据使用

[MIT 许可证](https://github.com/AllTick-Official/alltick-python/blob/main/LICENSE) 仅适用于 SDK 源代码。行情数据并非开源数据，使用及再分发须遵守 [AllTick 服务条款](https://alltick.co/terms)。行情按原样提供，不构成投资建议或可执行报价。交易所和指数名称仅用于说明，不代表合作或背书。
