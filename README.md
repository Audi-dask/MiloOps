# MiloOps

本机运行的告警诊断服务。通过 Web 管理 Prometheus、Pyroscope、Loki 和 LLM 的连接设置。

## 启动

需要 Python 3.11 或以上版本。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m miloops
```

打开 [http://127.0.0.1:8040](http://127.0.0.1:8040)。如果端口已占用，可以传入 `--port 8041`。

1. 选择 **Prometheus**，填入服务基础地址，如 `http://127.0.0.1:9090`，按需配置认证，然后保存。
2. 点 **测试连接**。MiloOps 会执行 `vector(1)` 检查 Prometheus 查询 API。
3. 在右侧执行 `up` 区间查询。页面显示实际时间窗、采样步长和返回的时间序列。

LLM 页面保存配置后，点 **测试连接**，用配置的模型执行一次简短的 Chat Completions 请求。
测试请求只包含固定文本，不带告警、指标或日志数据。

保存四项连接后，打开 [诊断聊天](http://127.0.0.1:8040/chat)。输入服务、现象和大致时间，支持工具调用的模型可以按需查询 Prometheus、Pyroscope CPU Profile 和 Loki，并在回答下显示查询证据。每条消息发起一次独立诊断。模型分析证据时每轮至少预留 30 秒，总诊断预算为 90 秒。

后续计划支持通过飞书群告警消息和 Alertmanager Webhook 回调自动触发故障诊断。

## 本机配置

默认把设置保存到仓库下的 `.data/connections.sqlite3`，可用 `MILOOPS_DB_PATH` 指定其他位置。密钥存入本地数据库，读取配置的 API 和 Web 页面仅显示凭据是否已保存。服务默认只监听 `127.0.0.1`。

同一地址、认证方式和用户名下，保存时把密钥留空会沿用原值。变更连接目标或用户名时需要重新填写。切换到无认证会清除已保存的密钥。

## HolmesGPT 参考

Prometheus 查询使用了 [HolmesGPT Prometheus 工具](https://github.com/HolmesGPT/holmesgpt/blob/2154132de/holmes/plugins/toolsets/prometheus/prometheus.py) 的表单请求和步长限点设计，并改写了 `adjust_step_for_max_points` 来适配 MiloOps 的数据结构和包含首尾的采样窗口。上游代码采用 Apache-2.0。

## 本地可观测性环境

需要 Docker 和 Docker Compose。在仓库根目录准备日志目录并启动五个服务。

```sh
mkdir -p .data/logs
docker compose up -d
docker compose ps
```

| 服务 | 本机入口 | Compose 内部地址 |
| --- | --- | --- |
| Grafana | http://127.0.0.1:3000 | http://grafana:3000 |
| Prometheus | http://127.0.0.1:9090 | http://prometheus:9090 |
| Pyroscope | http://127.0.0.1:4040 | http://pyroscope:4040 |
| Loki | http://127.0.0.1:3100 | http://loki:3100 |
| Promtail | — | http://promtail:9080 |

Grafana 首次启动默认使用 `admin` / `admin`，可在首次启动前通过
`MILOOPS_GRAFANA_PASSWORD` 覆盖初始密码。Prometheus、Pyroscope 和 Loki
已自动注册为 Grafana 数据源。MiloOps 在宿主机运行时，Web 连接配置使用表中的本机地址。

如果本机端口已被占用，启动时可分别设置 `MILOOPS_GRAFANA_PORT`、
`MILOOPS_PROMETHEUS_PORT`、`MILOOPS_PYROSCOPE_PORT` 或 `MILOOPS_LOKI_PORT`。
Grafana 内部的数据源地址不用随宿主机端口一起修改。

### 检查服务状态

```sh
curl -fsS http://127.0.0.1:3000/api/health
curl -fsS http://127.0.0.1:9090/-/ready
curl -fsS http://127.0.0.1:4040/ready
curl -fsS http://127.0.0.1:3100/ready
curl -fsSG 'http://127.0.0.1:9090/api/v1/query' --data-urlencode 'query=up'
```

首启时 Loki 和 Pyroscope 需要完成初始化，然后才会报告就绪。
Prometheus 的 `up` 查询预期返回五条序列，每条的值都是 `1`。
Grafana 的 **Connections → Data sources** 应显示 Prometheus、Pyroscope 和 Loki。

### 验证日志采集

Promtail 读取仓库内 `.data/logs/*.log`，其中 java-demo.log 使用 `service_name="java-demo"` 和 `job="java-demo"`，其他文件使用 `job="miloops"` 标签。
下面的命令会写入一条测试日志。

```sh
printf 'MiloOps log pipeline test\n' >> .data/logs/demo.log
```

等 Promtail 采集后，在 Grafana Explore 选择 Loki，执行
`{job="miloops"} |= "MiloOps log pipeline test"`。也可以直接查询 Loki API。

```sh
curl -fsSG 'http://127.0.0.1:3100/loki/api/v1/query_range' \
  --data-urlencode 'query={job="miloops"} |= "MiloOps log pipeline test"' \
  --data-urlencode 'limit=5'
```

返回的 `data.result` 中应包含刚写入的测试日志。应用接入 profiler 后，可在 Grafana
使用 Pyroscope 数据源查看采样数据。

Promtail 自 2026 年 3 月 2 日起已结束支持，这套 Compose 保留它用于本地联调。
[Grafana Promtail 生命周期说明](https://grafana.com/docs/loki/latest/send-data/promtail/)。

`docker compose down` 停掉这套服务并保留持久卷。

## 许可证

MiloOps 的原创代码以 [PolyForm Noncommercial License 1.0.0](LICENSE) 提供。
企业内部生产使用、商业托管以及其他商业用途需另行取得权利人的商业授权。

HolmesGPT 等第三方部分继续适用各自的许可证，详见 [第三方许可证声明](THIRD_PARTY_NOTICES.md)。
