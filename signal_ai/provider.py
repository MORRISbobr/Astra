"""Optional chat-completions transport for CPython. Never packaged into the Web Worker."""

from __future__ import annotations

import json
import os
import threading
import time
from http.client import HTTPException
from ipaddress import ip_address
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .llm import Json


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


def _loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


class ChatProvider:
    """One bounded request to an operator-configured endpoint, never a URL from React."""

    def __init__(
        self, url: str, model: str, *, key: str = "", grammar: bool = False, timeout: float = 15.0
    ):
        parsed = urlsplit(url)
        self.local = _loopback(parsed.hostname or "")
        if (
            not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.fragment
            or parsed.query
            or not parsed.path.endswith("/chat/completions")
            or not model.strip()
            or len(model) > 100
            or not model.isprintable()
            or (parsed.scheme != "https" and not (self.local and parsed.scheme == "http"))
        ):
            raise ValueError("Check ASTRA_LLM_URL and ASTRA_LLM_MODEL")
        self.url = url
        self.model = model
        self._key = key
        self.grammar = grammar
        self.timeout = timeout
        self._lock = threading.Lock()

    @classmethod
    def from_env(cls) -> ChatProvider | None:
        url = os.getenv("ASTRA_LLM_URL", "").strip()
        model = os.getenv("ASTRA_LLM_MODEL", "").strip()
        if not url and not model:
            return None
        return cls(
            url,
            model,
            key=os.getenv("ASTRA_LLM_KEY", ""),
            grammar=os.getenv("ASTRA_LLM_GRAMMAR") == "1",
        )

    def __call__(self, prompt: Json) -> Json:
        start = time.monotonic()
        result: Json = {"model": self.model}
        if not self._lock.acquire(blocking=False):
            return {**result, "error": "busy"}
        try:
            body: Json = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": prompt["system"]},
                    {"role": "user", "content": prompt["user"]},
                ],
                "temperature": 0,
                "max_tokens": 1 if self.grammar else 5,
                "stream": False,
            }
            if self.grammar:
                body.update(grammar=f"root ::= [{prompt['labels']}]", cache_prompt=True)
            headers = {"Content-Type": "application/json"}
            if self._key:
                headers["Authorization"] = "Bearer " + self._key
            req = Request(self.url, data=json.dumps(body).encode(), headers=headers)
            opener = build_opener(ProxyHandler({}), _NoRedirect())
            with opener.open(req, timeout=self.timeout) as response:
                raw = response.read(65537)
            if len(raw) > 65536:
                raise ValueError("Oversized response")
            data = json.loads(raw)
            usage = data.get("usage") or {}
            result.update(
                text=data["choices"][0]["message"]["content"],
                input=usage.get("prompt_tokens", 0),
                output=usage.get("completion_tokens", 0),
            )
        except TimeoutError:
            result["error"] = "timeout"
        except URLError as exc:
            result["error"] = "timeout" if isinstance(exc.reason, TimeoutError) else "unavailable"
        except (ValueError, TypeError, KeyError, AttributeError, IndexError):
            result["error"] = "invalid"
        except (OSError, RuntimeError, HTTPException):
            result["error"] = "unavailable"
        finally:
            self._lock.release()
        result["ms"] = round((time.monotonic() - start) * 1000)
        return result
