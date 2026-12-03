"""Explicitly configured hosted language-model transports. The default runtime is local."""

from dataclasses import dataclass, field
import json
import math
import os
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_KEYS = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY", "gemini": "GEMINI_API_KEY"}


class ProviderError(ValueError):
    """A configured provider failed or returned an unusable response."""


@dataclass(frozen=True)
class Provider:
    name: str
    model: str
    key: str = field(repr=False)
    timeout_seconds: float = 45.0
    retries: int = 1

    def complete(self, system: str, prompt: str) -> str:
        if not 1 <= self.timeout_seconds <= 120 or not 0 <= self.retries <= 2:
            raise ValueError("Provider timeout or retry count is outside the configured limit.")
        if self.name == "openai":
            url = "https://api.openai.com/v1/chat/completions"
            headers = {"Authorization": "Bearer " + self.key}
            body = {"model": self.model, "messages": [{"role": "system", "content": system},
                    {"role": "user", "content": prompt}], "max_completion_tokens": 2000, "store": False}
        elif self.name == "anthropic":
            url = "https://api.anthropic.com/v1/messages"
            headers = {"x-api-key": self.key, "anthropic-version": "2023-06-01"}
            body = {"model": self.model, "system": system, "max_tokens": 2000,
                    "messages": [{"role": "user", "content": prompt}]}
        elif self.name == "gemini":
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
            headers = {"x-goog-api-key": self.key}
            body = {"systemInstruction": {"parts": [{"text": system}]},
                    "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                    "generationConfig": {"maxOutputTokens": 2000}}
        else:
            raise ValueError("Unsupported provider")
        req = Request(url, data=json.dumps(body).encode(), headers={**headers, "Content-Type": "application/json"})
        payload = None
        for attempt in range(self.retries + 1):
            try:
                with build_opener(_NoRedirect()).open(req, timeout=self.timeout_seconds) as response:
                    payload = response.read(1_000_001)
                break
            except HTTPError as exc:
                if exc.code != 429 and not 500 <= exc.code <= 599:
                    raise ProviderError(
                        f"{self.name} returned HTTP {exc.code}. Check model, credentials and quota."
                    ) from None
                if attempt >= self.retries:
                    raise ProviderError(
                        f"{self.name} returned HTTP {exc.code} after {attempt + 1} attempt(s)."
                    ) from None
            except (TimeoutError, URLError, OSError):
                if attempt >= self.retries:
                    raise ProviderError(
                        f"Unable to reach {self.name} after {attempt + 1} attempt(s)."
                    ) from None
            time.sleep(min(0.25 * (2 ** attempt), 1.0))
        if payload is None:
            raise ProviderError(f"{self.name} returned no response.")
        if len(payload) > 1_000_000:
            raise ProviderError("Provider response exceeded the size limit.")
        try:
            data = json.loads(payload)
            if self.name == "openai":
                answer = data["choices"][0]["message"]["content"]
            elif self.name == "anthropic":
                answer = "".join(part["text"] for part in data["content"] if part["type"] == "text")
            else:
                answer = "".join(p["text"] for p in data["candidates"][0]["content"]["parts"]
                                 if "text" in p and not p.get("thought"))
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError("empty")
        except (TypeError, KeyError, IndexError, ValueError):
            raise ProviderError(f"{self.name} returned no usable text response.") from None
        return answer.strip()


def configured(name: str | None = None, model: str | None = None) -> Provider | None:
    name = (name or os.getenv("NEXUSTRACE_PROVIDER", "local")).lower()
    if name == "local":
        return None
    if name not in _KEYS:
        raise ValueError("Choose local, openai, anthropic or gemini.")
    model = model or os.getenv("NEXUSTRACE_MODEL", "")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:-]{0,127}", model):
        raise ValueError("Set --model or NEXUSTRACE_MODEL to an accessible provider model ID.")
    key = os.getenv(_KEYS[name])
    if not key:
        raise ValueError(f"Set {_KEYS[name]} to use {name}, or select the local provider.")
    try:
        timeout = float(os.getenv("NEXUSTRACE_PROVIDER_TIMEOUT", "45"))
        retries = int(os.getenv("NEXUSTRACE_PROVIDER_RETRIES", "1"))
    except ValueError as exc:
        raise ValueError("Provider timeout and retry count must be numeric.") from exc
    if not math.isfinite(timeout) or not 1 <= timeout <= 120 or not 0 <= retries <= 2:
        raise ValueError("Provider timeout must be 1–120 seconds and retries must be 0–2.")
    return Provider(name, model, key, timeout, retries)
