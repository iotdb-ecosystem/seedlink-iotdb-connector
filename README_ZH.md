# SeedLink 到 IoTDB 写入器

[English](README.md) | 中文

通过 ObsPy 从 SeedLink 服务器实时接收地震波形，并通过 `apache-iotdb` Python
客户端的原生 RPC 接口写入 Apache IoTDB。

[![CI](https://github.com/iotdb-ecosystem/seedlink-iotdb-connector/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/iotdb-ecosystem/seedlink-iotdb-connector/actions/workflows/ci.yml)

## 功能

- 使用 `obspy.clients.seedlink.easyseedlink.EasySeedLinkClient` 订阅 SeedLink
  服务器上的 `NET.STA.CHA` 数据流。
- 按需创建 `root.<database>.seismic.<net>.<sta>.<loc>.<cha>.sample` 时间序列
  （`DOUBLE` 类型、`GORILLA` 编码）；每个数据流分量都做 base32 编码，转换成
  合法的路径片段。
- 通过 Tree RPC 端口打开的 `SessionPool`，以每批 `IOTDB_BATCH_SIZE` 行
  （默认 `10000`）的 IoTDB `Tablet` 写入采样点。
- 时间戳以毫秒存储；采样率高于 1000 Hz 时直接报错，而不是让采样点时间戳冲突。

## 兼容性

| 组件 | 支持情况 |
| --- | --- |
| Apache IoTDB 服务端 | 2.0.x，Tree 模型，`timestamp_precision=ms` |
| 数据模型 | Tree（`root.<database>.seismic.<stream>.sample`） |
| 协议 | 端口 `6667` 上的原生 Thrift RPC（非 REST、非 MQTT） |
| Python | 3.9 和 3.12（两者均在 CI 中运行） |

依赖版本固定在 `requirements-iotdb.txt`：`apache-iotdb>=2.0.10,<2.1.0` 和
`obspy>=1.4.0`。

## 构建

需要 Python 3.9 或更高版本，以及可访问 PyPI 的网络。本项目不发布安装包，
脚本直接在代码检出目录中运行。

```sh
git clone https://github.com/iotdb-ecosystem/seedlink-iotdb-connector.git
cd seedlink-iotdb-connector
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-iotdb.txt
```

## 测试

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

CI 运行的就是这条命令。`tests/test_iotdb.py` 用 mock 替换了会话池，因此不需要
IoTDB 服务端、也不需要 SeedLink 连接即可通过；它覆盖路径编码、Tablet 分批、
毫秒时间戳以及 `SEEDLINK_STREAMS` 解析。

以下内容需要真实环境，因此不在 CI 中运行：

- `tests/test_live_iotdb.py` 会写入并查询真实 Tablet；只有在设置了
  `IOTDB_TEST_PORT`、`IOTDB_TEST_USER` 和 `IOTDB_TEST_PASSWORD` 时才会执行。
- 从 `rtserve.iris.washington.edu` 接收数据，以及用 ObsPy 解码真实 MiniSEED
  数据包。

## 配置

所有配置都来自环境变量。

| 变量 | 默认值 | 含义 |
| --- | --- | --- |
| `IOTDB_HOST` | `127.0.0.1` | IoTDB RPC 主机 |
| `IOTDB_PORT` | `6667` | IoTDB RPC 端口 |
| `IOTDB_USER` | `root` | IoTDB 用户名 |
| `IOTDB_PASSWORD` | `root` | IoTDB 密码 |
| `IOTDB_DATABASE` | `iotdb_seismic` | Tree 数据库，`name` 或 `root.name` |
| `IOTDB_BATCH_SIZE` | `10000` | 每个 Tablet 的采样点数 |
| `IOTDB_CONNECTION_TIMEOUT_MS` | `30000` | 连接超时（毫秒） |
| `SEEDLINK_SERVER` | `rtserve.iris.washington.edu:18000` | SeedLink 端点 |
| `SEEDLINK_STREAMS` | `IU.ANMO.BHZ,IU.ADK.BHZ` | 逗号分隔的 `NET.STA.CHA` |
| `LOG_LEVEL` | `INFO` | 日志级别 |

```sh
export IOTDB_HOST=127.0.0.1
export IOTDB_DATABASE=seismic
export SEEDLINK_STREAMS=IU.ANMO.BHZ,IU.ADK.BHZ
```

## 用法

```sh
python -m pip install -r requirements-iotdb.txt
IOTDB_DATABASE=seismic python seedlink2iotdb.py
```

写入器会一直运行，直到被中断；`Ctrl+C` 会关闭会话池。使用默认配置时，采样点
会写入 `root.iotdb_seismic.seismic.<编码后的数据流>.sample`。

## 项目状态

独立项目。在此维护；欢迎贡献与商谈采用事宜。

## 上游来源

本项目是 [`schenton/seedlink2taos_py`](https://github.com/schenton/seedlink2taos_py) 的 Apache IoTDB 对应实现，该上游是面向 TDengine 的数据管道集成。上游采用 Apache-2.0 协议，本项目改编自上游的部分沿用该协议，署名见 [NOTICE](NOTICE)。

## 许可证

Apache-2.0，详见 [LICENSE](LICENSE)。
