import json
import math
from datetime import datetime, timedelta, timezone

import httpx

from .settings import Auth, ConnectionSettings


MAX_POINTS = 120
MAX_SERIES = 20
MAX_RESPONSE_BYTES = 1024 * 1024


class PrometheusError(Exception):
    pass


def adjust_step_for_max_points(
    start: datetime, end: datetime, step_seconds: int
) -> int:
    """Keep both inclusive endpoints within the sample budget."""
    # Adapted from HolmesGPT's adjust_step_for_max_points (Apache-2.0).
    # MiloOps accepts datetimes, uses an integer step, and includes both endpoints.
    duration = (end - start).total_seconds()
    return max(step_seconds, math.ceil(duration / (MAX_POINTS - 1)))


class PrometheusClient:
    """Read-only adapter for the Prometheus HTTP API."""

    def __init__(self, settings: ConnectionSettings) -> None:
        self.settings = settings

    def test_connection(self) -> None:
        data = self._query("query", {"query": "vector(1)"})
        if data["resultType"] != "vector" or not data["result"]:
            raise PrometheusError("Prometheus 探测查询没有返回预期的样本")

    def query_range(self, query: str, minutes: int, step_seconds: int) -> dict:
        end = datetime.now(timezone.utc).replace(microsecond=0)
        start = end - timedelta(minutes=minutes)
        step = adjust_step_for_max_points(start, end, step_seconds)
        params = {
            "query": query,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "step": str(step),
            "limit": str(MAX_SERIES),
        }
        data = self._query("query_range", params)
        if data["resultType"] != "matrix":
            raise PrometheusError("Prometheus 未返回时间序列矩阵")
        result = data["result"]
        return {
            "query": query,
            "start": params["start"],
            "end": params["end"],
            "step_seconds": step,
            "series_limit": MAX_SERIES,
            "result": result[:MAX_SERIES],
        }

    def _query(self, endpoint: str, params: dict[str, str]) -> dict:
        # Follows HolmesGPT's range-query form encoding and per-query deadline.
        headers = {"Accept": "application/json"}
        auth = None
        if self.settings.auth == Auth.BEARER:
            headers["Authorization"] = f"Bearer {self.settings.secret}"
        if self.settings.auth == Auth.BASIC:
            auth = (self.settings.username, self.settings.secret)
        if self.settings.tenant:
            headers["X-Scope-OrgID"] = self.settings.tenant
        if any(not value.isascii() for value in headers.values()):
            raise PrometheusError("Prometheus 的请求头只能使用 ASCII 字符")

        timeout = self.settings.timeout
        try:
            with httpx.Client(
                timeout=timeout, follow_redirects=False, trust_env=False
            ) as client, client.stream(
                "POST",
                f"{self.settings.url}/api/v1/{endpoint}",
                data={**params, "timeout": f"{timeout}s"},
                headers=headers,
                auth=auth,
            ) as response:
                body = bytearray()
                for chunk in response.iter_bytes(chunk_size=8192):
                    body.extend(chunk)
                    if len(body) > MAX_RESPONSE_BYTES:
                        raise PrometheusError("响应超过 1 MiB，请缩小查询范围或匹配的时间序列")
                payload = self._decode_response(body, response.status_code)
        except httpx.TimeoutException as exc:
            raise PrometheusError("Prometheus 查询超时") from exc
        except (httpx.RequestError, httpx.InvalidURL) as exc:
            raise PrometheusError(f"无法连接 Prometheus（{type(exc).__name__}）") from exc

        if not isinstance(payload, dict):
            raise PrometheusError("Prometheus 响应格式无效")
        if payload.get("status") != "success":
            raise PrometheusError(self._error_detail(200, payload))
        data = payload.get("data")
        if (
            not isinstance(data, dict)
            or not isinstance(data.get("resultType"), str)
            or not isinstance(data.get("result"), list)
        ):
            raise PrometheusError("Prometheus 响应缺少时间序列结果")
        return data

    def _decode_response(self, body: bytearray, status: int) -> dict:
        try:
            payload = json.loads(body)
        except (UnicodeError, ValueError) as exc:
            raise PrometheusError(f"Prometheus 返回 HTTP {status}，响应不是有效 JSON") from exc
        if not 200 <= status < 300:
            raise PrometheusError(self._error_detail(status, payload))
        return payload

    def _error_detail(self, status: int, payload: object) -> str:
        detail = payload.get("error", "") if isinstance(payload, dict) else ""
        if not isinstance(detail, str):
            detail = ""
        if self.settings.secret:
            detail = detail.replace(self.settings.secret, "[已隐藏]")
        summary = f"Prometheus 查询失败（HTTP {status}）"
        return f"{summary}：{detail[:300]}" if detail else summary
