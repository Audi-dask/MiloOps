import json
import time

import httpx

from .settings import ConnectionSettings


MAX_PROBE_TOKENS = 32
MAX_PROBE_RESPONSE_BYTES = 64 * 1024
CHAT_COMPLETIONS_PATH = "/chat/completions"


class LLMConnectionError(Exception):
    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


def probe_model(settings: ConnectionSettings) -> int:
    """Send a small chat request using only the saved model and connection."""
    url = settings.url
    if not url.endswith(CHAT_COMPLETIONS_PATH):
        url += CHAT_COMPLETIONS_PATH
    headers, auth = settings.request_auth()
    headers["Accept"] = "application/json"
    if any(not value.isascii() for value in headers.values()):
        raise LLMConnectionError("Bearer Token 只能使用 ASCII 字符")

    body = {
        "model": settings.model.strip(),
        "messages": [{"role": "user", "content": "Reply with OK."}],
        "stream": False,
    }
    started = time.monotonic()
    deadline = started + settings.timeout
    try:
        with httpx.Client(follow_redirects=False, trust_env=False) as client:
            status, payload = _request(
                client, url, headers, auth, {**body, "max_tokens": MAX_PROBE_TOKENS},
                deadline,
            )
            if _rejects_max_tokens(status, payload):
                status, payload = _request(
                    client, url, headers, auth,
                    {**body, "max_completion_tokens": MAX_PROBE_TOKENS}, deadline,
                )
    except httpx.TimeoutException as exc:
        raise LLMConnectionError("LLM 请求超时，请检查网络或调大超时时间", 504) from exc
    except (httpx.RequestError, httpx.InvalidURL) as exc:
        raise LLMConnectionError(
            f"无法连接 LLM 服务（{type(exc).__name__}），请检查地址和网络"
        ) from exc

    _check_completion(status, payload)
    return round((time.monotonic() - started) * 1000)


def _request(
    client: httpx.Client,
    url: str,
    headers: dict[str, str],
    auth: tuple[str, str] | None,
    body: dict[str, object],
    deadline: float,
) -> tuple[int, object]:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise LLMConnectionError("LLM 请求超时，请检查网络或调大超时时间", 504)

    with client.stream(
        "POST", url, headers=headers, auth=auth, json=body, timeout=remaining
    ) as response:
        content = bytearray()
        for chunk in response.iter_bytes(chunk_size=4096):
            if time.monotonic() >= deadline:
                raise LLMConnectionError("LLM 请求超时，请检查网络或调大超时时间", 504)
            content.extend(chunk)
            if len(content) > MAX_PROBE_RESPONSE_BYTES:
                raise LLMConnectionError("LLM 的测试响应超过 64 KiB")
        try:
            payload = json.loads(content)
        except (UnicodeError, ValueError):
            payload = None
        return response.status_code, payload


def _rejects_max_tokens(status: int, payload: object) -> bool:
    if status not in {400, 422} or not isinstance(payload, dict):
        return False
    error = payload.get("error")
    if not isinstance(error, dict):
        return False
    code = error.get("code")
    parameter = error.get("param")
    message = str(error.get("message", "")).lower()
    mentions_legacy_field = parameter == "max_tokens" or "max_tokens" in message
    unsupported = code in ("unsupported_parameter", "unknown_parameter") or any(
        phrase in message
        for phrase in ("unsupported", "not supported", "unrecognized", "unknown", "unexpected")
    )
    return mentions_legacy_field and unsupported


def _check_completion(status: int, payload: object) -> None:
    if not 200 <= status < 300:
        hints = {
            400: "服务拒绝了测试请求，请核对模型名和 Chat Completions 兼容性",
            401: "认证失败，请检查 API Key",
            403: "访问被拒绝，请检查 API Key 的模型权限",
            404: "找不到接口或模型，请检查 API 基础地址和模型名",
            429: "触发限流或额度不足，请检查服务商配额",
        }
        hint = hints.get(status, "请检查模型服务状态、地址和配置")
        raise LLMConnectionError(f"LLM 测试失败（HTTP {status}），{hint}")

    if not isinstance(payload, dict):
        raise LLMConnectionError("LLM 返回的不是有效 JSON，请检查 API 地址")
    choices = payload.get("choices")
    first = choices[0] if isinstance(choices, list) and choices else None
    message = first.get("message") if isinstance(first, dict) else None
    if not isinstance(message, dict) or message.get("role") != "assistant":
        raise LLMConnectionError("LLM 未返回标准的 Chat Completions 响应，请检查接口兼容性")
