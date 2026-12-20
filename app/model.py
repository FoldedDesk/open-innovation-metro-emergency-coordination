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


def settings():
    return {**dotenv_values(ROOT / ".env", interpolate=False), **os.environ}


class ReplayModel:
    mode = "replay"
    name = "local-replay"

    async def generate(self, *, system, payload):
        return candidate(payload)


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
        async with httpx.AsyncClient(
            timeout=15, follow_redirects=False, transport=self._transport
        ) as client:
            response = await client.post(
                self.url, headers={"Authorization": f"Bearer {self._key}"}, json=body
            )
            response.raise_for_status()
            value = json.loads(response.json()["choices"][0]["message"]["content"])
        if not isinstance(value, dict):
            raise TypeError("模型结果必须是一个 JSON 对象")
        return value


def load_model(config):
    mode = config.get("AGENT_MODE", "replay")
    if mode == "replay":
        return ReplayModel()
    if mode != "model":
        raise ValueError("AGENT_MODE 必须为 replay 或 model")
    names = ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY")
    missing = [k for k in names if not (config.get(k) or "").strip()]
    if missing:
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
            raise
        else:
            trace["status"] = "ok"
            return result
        finally:
            trace["elapsed_ms"] = round((monotonic() - start) * 1000)
