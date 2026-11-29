import asyncio
import base64
import hashlib
import ipaddress
import json
import logging
import socket
import time
from urllib.parse import urlsplit

import httpx
from cryptography.fernet import Fernet
from jsonschema import Draft202012Validator

from .graph import bounded_json, digest, json_text


logger = logging.getLogger(__name__)


class NodeError(Exception):
    def __init__(self, code: str, *, transient=False, unknown=False):
        super().__init__(code)
        self.code = code
        self.transient = transient
        self.unknown = unknown


def cipher(access_key: str) -> Fernet:
    key = hashlib.scrypt(access_key.encode(), salt=b"agentflow-credential-v1", n=16384, r=8, p=1, dklen=32)
    return Fernet(base64.urlsafe_b64encode(key))


def connector_url(settings, alias: str) -> str:
    url = settings.connectors.get(alias, "")
    try:
        parts = urlsplit(url)
        valid = (parts.scheme == "https" and parts.hostname and parts.port in (None, 443)
                 and not any((parts.username, parts.password, parts.query, parts.fragment))
                 and parts.hostname == parts.netloc.lower().removesuffix(":443")
                 and parts.hostname.isascii()
                 and url.isascii() and not any(ord(char) < 33 for char in url) and "\\" not in url)
    except ValueError:
        valid = False
    if not valid:
        raise NodeError("CONNECTOR_NOT_ALLOWED")
    return url


async def resolve_public(host: str) -> str:
    try:
        addresses = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        ips = tuple(dict.fromkeys(address[4][0] for address in addresses))
        parsed = tuple(ipaddress.ip_address(ip) for ip in ips)
    except (OSError, ValueError) as exc:
        raise NodeError("CONNECTOR_DNS_FAILED") from exc
    if not parsed or any(not ip.is_global or ip.is_multicast or (ip.version == 6 and (
        ip.ipv4_mapped is not None or ip.sixtofour is not None or ip.teredo is not None
        or ip in ipaddress.ip_network("64:ff9b::/96") or ip in ipaddress.ip_network("64:ff9b:1::/48")
    )) for ip in parsed):
        raise NodeError("CONNECTOR_ADDRESS_BLOCKED")
    return ips[0]


async def send_http(url: str, payload, key: str, token: str | None) -> dict:
    target = httpx.URL(url)
    try:
        async with asyncio.timeout(12):
            pinned = target.copy_with(host=await resolve_public(target.host))
            headers = {"Host": target.host, "Content-Type": "application/json",
                       "Accept": "application/json", "Idempotency-Key": key}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=10) as client:
                async with client.stream("POST", pinned, headers=headers, content=json_text(payload),
                                         extensions={"sni_hostname": target.host}) as response:
                    if not 200 <= response.status_code < 300:
                        raise NodeError("EFFECT_UNCONFIRMED", unknown=True)
                    # Only the receipt is needed. Arbitrary remote bodies are never fed into the graph.
                    return {"status": response.status_code, "idempotency_key": key}
    except (httpx.HTTPError, TimeoutError) as exc:
        raise NodeError("EFFECT_UNCONFIRMED", unknown=True) from exc


class OllamaProvider:
    def __init__(self, settings):
        self.settings = settings
        self.url = settings.ollama_url.rstrip("/")

    @staticmethod
    def capabilities():
        # LLMProvider contract. Embeddings and model tool calls are not part of this release.
        return {"chat": True, "json_schema": True, "streaming": True, "embed": False, "tools": False}

    async def embed(self, texts):
        raise NodeError("CAPABILITY_UNAVAILABLE")

    async def health(self):
        try:
            async with httpx.AsyncClient(timeout=3, trust_env=False) as client:
                response = await client.get(f"{self.url}/api/tags")
                response.raise_for_status()
                tags = response.json()["models"]
            return {"available": True, "capabilities": self.capabilities(), "models": [
                {"name": item["name"], "digest": item.get("digest"), "quantization": item.get("details", {}).get("quantization_level")}
                for item in tags if not item.get("remote_host") and not item.get("remote_model")
                and "cloud" not in item["name"].lower() and item.get("size", 0) > 0
            ]}
        except (ValueError, TypeError, KeyError, httpx.HTTPError):
            return {"available": False, "capabilities": self.capabilities(), "models": []}

    async def chat(self, config, value, on_progress=None):
        health = await self.health()
        if not health["available"]:
            raise NodeError("MODEL_UNAVAILABLE", transient=True)
        model = next((item for item in health["models"] if item["name"] == config["model"]), None)
        if not model:
            raise NodeError("MODEL_NOT_INSTALLED")
        prompt_id = digest(config["prompt"])
        # A byte ceiling conservatively protects small context windows even for multilingual data.
        content = json_text(value)
        relative_budget = self.settings.context - config["max_tokens"] - 512
        if len(content) + len(config["prompt"].encode()) + len(json_text(config["schema"])) > relative_budget:
            raise NodeError("MODEL_INPUT_TOO_LARGE")
        payload = {
            "model": config["model"], "stream": True, "think": False,
            "format": config["schema"],
            "messages": [
                {"role": "system", "content": config["prompt"]},
                {"role": "user", "content": content},
            ],
            "options": {"num_ctx": self.settings.context, "num_predict": config["max_tokens"], "temperature": 0},
        }
        fragments, size, received, final = [], 0, 0, None
        started = time.perf_counter()
        first = None
        try:
            async with asyncio.timeout(config["timeout"]):
                async with httpx.AsyncClient(trust_env=False, timeout=config["timeout"]) as client:
                    async with client.stream("POST", f"{self.url}/api/chat", json=payload) as response:
                        if response.status_code in {408, 429} or response.status_code >= 500:
                            raise NodeError("MODEL_UNAVAILABLE", transient=True)
                        if response.status_code >= 400:
                            raise NodeError("MODEL_REQUEST_REJECTED")
                        buffer = bytearray()
                        async for chunk in response.aiter_bytes():
                            received += len(chunk)
                            if received > 1024 * 1024:
                                raise NodeError("MODEL_RESPONSE_TOO_LARGE")
                            buffer.extend(chunk)
                            while (newline := buffer.find(b"\n")) >= 0:
                                line = bytes(buffer[:newline])
                                del buffer[:newline + 1]
                                if not line.strip():
                                    continue
                                item = json.loads(line)
                                if item.get("error"):
                                    raise NodeError("MODEL_GENERATION_FAILED", transient=True)
                                fragment = item.get("message", {}).get("content", "")
                                if fragment:
                                    if first is None:
                                        first = round((time.perf_counter() - started) * 1000)
                                    fragments.append(fragment)
                                    size += len(fragment)
                                    if size > 32768:
                                        raise NodeError("MODEL_RESPONSE_TOO_LARGE")
                                    if on_progress:
                                        on_progress("".join(fragments), len(fragments))
                                if item.get("done"):
                                    final = item
                        if buffer.strip():
                            raise NodeError("MODEL_INCOMPLETE", transient=True)
        except (httpx.HTTPError, TimeoutError) as exc:
            raise NodeError("MODEL_TIMEOUT", transient=True) from exc
        except (AttributeError, TypeError, UnicodeError, ValueError) as exc:
            raise NodeError("MODEL_INVALID_RESPONSE") from exc
        if not final:
            raise NodeError("MODEL_INCOMPLETE", transient=True)
        try:
            value = json.loads("".join(fragments))
            bounded_json(value)
        except (ValueError, RecursionError) as exc:
            raise NodeError("MODEL_INVALID_JSON") from exc
        if not Draft202012Validator(config["schema"]).is_valid(value):
            raise NodeError("MODEL_SCHEMA_MISMATCH")
        metrics = {"model": model["name"], "model_digest": model["digest"], "quantization": model["quantization"],
                   "prompt_sha256": prompt_id, "context": self.settings.context, "first_token_ms": first,
                   "duration_ms": round((time.perf_counter() - started) * 1000),
                   "input_tokens": final.get("prompt_eval_count"), "output_tokens": final.get("eval_count")}
        duration = final.get("eval_duration")
        if duration and final.get("eval_count"):
            metrics["tokens_per_second"] = round(final["eval_count"] * 1_000_000_000 / duration, 1)
        return value, metrics
