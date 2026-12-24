"""Server-side configuration and a JSON-only Chat Completions adapter."""

import json
import os
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

import httpx
from dotenv import dotenv_values

from app.replay import candidate

ROOT = Path(__file__).resolve().parents[1]
DEEPSEEK_BASES = {"https://api.deepseek.com", "https://api.deepseek.com/v1"}


def settings():
    return {**dotenv_values(ROOT / ".env", interpolate=False), **os.environ}


class ReplayModel:
    mode = "replay"
    name = "local-replay"

    async def generate(self, *, system, payload):
        return candidate(payload)


class IncompleteCompletion(ValueError):
    """The provider did not finish a normal text response."""


class ChatModel:
    mode = "model"

    def __init__(self, url, name, key, *, transport=None):
        parts = urlsplit(url)
        local = parts.hostname in ("localhost", "127.0.0.1", "::1")
        if (
            not parts.hostname
            or parts.username is not None
            or parts.query
            or parts.fragment
            or not (parts.scheme == "https" or (parts.scheme == "http" and local))
        ):
            raise ValueError("LLM_BASE_URL 需使用 HTTPS 或本机 HTTP，且不得包含凭据、查询或片段")
        self.url = url.rstrip("/") + "/chat/completions"
        self._deepseek = url.rstrip("/") in DEEPSEEK_BASES
        self.name = name
        self._key = key
        self._transport = transport

    async def generate(self, *, system, payload):
        body = {
            "model": self.name,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
            "response_format": {"type": "json_object"},
        }
        if self._deepseek:
            # Keep the short JSON assessment within the scheduler's 15-second budget.
            body["thinking"] = {"type": "disabled"}
        async with httpx.AsyncClient(
            timeout=15, follow_redirects=False, transport=self._transport
        ) as client:
            response = await client.post(
                self.url, headers={"Authorization": f"Bearer {self._key}"}, json=body
            )
            response.raise_for_status()
            choice = response.json()["choices"][0]
            # Older compatible services can omit finish_reason. DeepSeek must confirm it.
            finish = choice.get("finish_reason")
            if (self._deepseek or "finish_reason" in choice) and finish != "stop":
                raise IncompleteCompletion("模型未正常结束，拒绝采用候选结论")
            value = json.loads(choice["message"]["content"])
        if not isinstance(value, dict):
            raise TypeError("模型结果必须是一个 JSON 对象")
        return value


def load_model(config):
    mode = config.get("AGENT_MODE", "replay")
    if mode == "replay":
        return ReplayModel()
    if mode != "model":
        raise ValueError("AGENT_MODE 必须为 replay 或 model")
    base = (config.get("LLM_BASE_URL") or "").strip().rstrip("/")
    key_name = "LLM_API_KEY"
    if base in DEEPSEEK_BASES and (config.get("DEEPSEEK_API_KEY") or "").strip():
        key_name = "DEEPSEEK_API_KEY"
    names = ("LLM_BASE_URL", "LLM_MODEL", key_name)
    missing = [k for k in names if not (config.get(k) or "").strip()]
    if missing:
        if base in DEEPSEEK_BASES and "LLM_API_KEY" in missing:
            missing[-1] = "DEEPSEEK_API_KEY 或 LLM_API_KEY"
        raise ValueError("模型配置缺少 " + "、".join(missing))
    return ChatModel(*(config[k].strip() for k in names))


class TracedModel:
    """One task's audit metadata. Never retain messages, responses or error text."""

    def __init__(self, adapter):
        self._adapter = adapter
        self.calls = []

    async def generate(self, *, system, payload):
        start = monotonic()
        trace = {"model": self._adapter.name, "status": "cancelled"}
        self.calls.append(trace)
        try:
            result = await self._adapter.generate(system=system, payload=payload)
        except Exception as exc:
            trace.update(status="error", error_type=type(exc).__name__)
            if isinstance(exc, httpx.HTTPStatusError):
                trace["http_status"] = exc.response.status_code
            if isinstance(exc, httpx.TimeoutException):
                raise TimeoutError("模型请求超时") from exc
            raise
        else:
            trace["status"] = "ok"
            return result
        finally:
            trace["elapsed_ms"] = round((monotonic() - start) * 1000)
