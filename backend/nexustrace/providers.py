"""Explicitly configured hosted language-model transports. The default runtime is local."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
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


_KEYS = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}
_MAX_CONTEXT_BYTES = 40_000
_MAX_OUTPUT_TOKENS = 4000
_DEFAULT_GEMINI_MODEL = "gemini-3.5-flash"


def _retry_after(headers):
    value = headers.get("Retry-After") if headers else None
    if not value:
        return 0.0
    try:
        delay = float(value)
    except ValueError:
        try:
            delay = (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()
        except (TypeError, ValueError, OverflowError):
            return 0.0
    return max(0.0, delay) if math.isfinite(delay) else 0.0


class ProviderError(ValueError):
    """A configured provider failed or returned an unusable response."""


@dataclass(frozen=True)
class Provider:
    name: str
    model: str
    key: str = field(repr=False)
    timeout_seconds: float = 45.0
    retries: int = 1
    project: str | None = None
    location: str | None = None

    def complete(self, system: str, prompt: str, *, response_json_schema: dict | None = None) -> str:
        if len(system.encode()) + len(prompt.encode()) > _MAX_CONTEXT_BYTES:
            raise ProviderError("Hosted context exceeded the local byte budget.")
        if self.name == "gemini":
            return self._vertex_complete(system, prompt, response_json_schema)
        if self.name == "openai":
            url = "https://api.openai.com/v1/chat/completions"
            headers = {"Authorization": "Bearer " + self.key}
            body = {"model": self.model, "messages": [{"role": "system", "content": system},
                    {"role": "user", "content": prompt}], "max_completion_tokens": _MAX_OUTPUT_TOKENS,
                    "response_format": {"type": "json_object"}, "store": False}
        elif self.name == "anthropic":
            url = "https://api.anthropic.com/v1/messages"
            headers = {"x-api-key": self.key, "anthropic-version": "2023-06-01"}
            body = {"model": self.model, "system": system, "max_tokens": _MAX_OUTPUT_TOKENS,
                    "messages": [{"role": "user", "content": prompt}]}
        else:
            raise ValueError("Unsupported provider")
        req = Request(url, data=json.dumps(body).encode(), headers={**headers, "Content-Type": "application/json"})
        data = self._response(req)
        try:
            if self.name == "openai":
                answer = data["choices"][0]["message"]["content"]
            elif self.name == "anthropic":
                answer = "".join(part["text"] for part in data["content"] if part["type"] == "text")
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError("empty")
        except (TypeError, KeyError, IndexError, ValueError) as exc:
            raise ProviderError(f"{self.name} returned no usable text response.") from exc
        return answer.strip()

    def probe(self):
        """Check configured model metadata without sending a prompt or evidence."""
        if self.name == "gemini":
            from google.auth.exceptions import GoogleAuthError
            from google.genai.errors import APIError
            import httpx2

            try:
                client = self._vertex_client(self.timeout_seconds, retries=0)
            except APIError as exc:
                raise ProviderError(f"gemini model access check failed (HTTP {exc.code}).") from None
            except GoogleAuthError:
                raise ProviderError("Application Default Credentials are unavailable for Vertex AI.") from None
            try:
                model = client.models.get(model=self.model)
                name = getattr(model, "name", None)
                if name and self.model not in name:
                    raise ProviderError("gemini did not confirm access to the configured model.")
            except APIError as exc:
                raise ProviderError(f"gemini model access check failed (HTTP {exc.code}).") from None
            except GoogleAuthError:
                raise ProviderError("Vertex AI rejected the configured Application Default Credentials.") from None
            except (TimeoutError, httpx2.TransportError, OSError):
                raise ProviderError("gemini model access check could not reach Vertex AI.") from None
            finally:
                client.close()
            return
        if self.name == "openai":
            url = f"https://api.openai.com/v1/models/{self.model}"
            headers = {"Authorization": "Bearer " + self.key}
        elif self.name == "anthropic":
            url = f"https://api.anthropic.com/v1/models/{self.model}"
            headers = {"x-api-key": self.key, "anthropic-version": "2023-06-01"}
        else:
            raise ValueError("Unsupported provider")
        result = self._response(Request(url, headers=headers), check=True)
        if result.get("id", result.get("name")) not in {self.model, f"models/{self.model}"}:
            raise ProviderError(f"{self.name} did not confirm access to the configured model.")

    def _response(self, req, *, check=False):
        if not 1 <= self.timeout_seconds <= 120 or not 0 <= self.retries <= 2:
            raise ValueError("Provider timeout or retry count is outside the configured limit.")
        limit = min(10, self.timeout_seconds) if check else self.timeout_seconds
        deadline = time.monotonic() + limit
        retries = 0 if check else self.retries
        opener = build_opener(_NoRedirect())
        payload = None
        for attempt in range(retries + 1):
            delay = min(0.25 * (2 ** attempt), 1.0)
            try:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ProviderError(f"{self.name} exceeded the configured request deadline.")
                with opener.open(req, timeout=min(remaining, limit / (retries + 1))) as response:
                    payload = response.read(1_000_001)
                break
            except HTTPError as exc:
                if exc.code != 429 and not 500 <= exc.code <= 599:
                    raise ProviderError(
                        f"{self.name} returned HTTP {exc.code}. Check model, credentials and quota."
                    ) from None
                delay = max(delay, _retry_after(exc.headers))
                if attempt >= retries or time.monotonic() + delay >= deadline:
                    raise ProviderError(
                        f"{self.name} returned HTTP {exc.code} after {attempt + 1} attempt(s)."
                    ) from None
            except (TimeoutError, URLError, OSError):
                if attempt >= retries:
                    raise ProviderError(
                        f"Unable to reach {self.name} after {attempt + 1} attempt(s)."
                    ) from None
            time.sleep(min(delay, max(0, deadline - time.monotonic())))
        if payload is None:
            raise ProviderError(f"{self.name} returned no response.")
        if len(payload) > 1_000_000:
            raise ProviderError("Provider response exceeded the size limit.")
        try:
            data = json.loads(payload)
            if not isinstance(data, dict):
                raise ValueError("expected a JSON object")
        except (TypeError, ValueError) as exc:
            raise ProviderError(f"{self.name} returned invalid response JSON.") from exc
        return data


    def _vertex_client(self, timeout_seconds: float, *, retries: int | None = None):
        from google.auth.exceptions import GoogleAuthError
        from google import genai
        from google.genai import types

        if not self.project or not self.location:
            raise ProviderError("Set NEXUSTRACE_VERTEX_PROJECT and NEXUSTRACE_VERTEX_LOCATION for Vertex AI.")
        attempts = self.retries if retries is None else retries
        if (not math.isfinite(timeout_seconds) or not 1 <= timeout_seconds <= 120
                or not 0 <= attempts <= 2):
            raise ValueError("Provider timeout must be 1–120 seconds and retries must be 0–2.")
        http_options = types.HttpOptions(
            timeout=max(1000, int(timeout_seconds * 1000)),
            retry_options=types.HttpRetryOptions(
                attempts=attempts + 1,
                initial_delay=0.25,
                max_delay=1.0,
                exp_base=2.0,
                http_status_codes=[408, 429, 500, 502, 503, 504],
            ),
        )
        try:
            return genai.Client(
                enterprise=True,
                project=self.project,
                location=self.location,
                http_options=http_options,
            )
        except GoogleAuthError:
            raise ProviderError("Application Default Credentials are unavailable for Vertex AI.") from None

    def _vertex_complete(self, system: str, prompt: str, response_json_schema: dict | None = None) -> str:
        from google.auth.exceptions import GoogleAuthError
        from google.genai import types
        from google.genai.errors import APIError
        import httpx2

        deadline = time.monotonic() + self.timeout_seconds
        transient_statuses = {408, 429, 500, 502, 503, 504}
        for attempt in range(self.retries + 1):
            remaining = deadline - time.monotonic()
            if remaining < 1:
                raise ProviderError("gemini exceeded the configured Vertex AI deadline.")
            attempt_timeout = remaining
            try:
                client = self._vertex_client(attempt_timeout, retries=0)
            except GoogleAuthError:
                raise ProviderError("Application Default Credentials are unavailable for Vertex AI.") from None
            try:
                response = client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system,
                        response_mime_type="application/json",
                        response_json_schema=response_json_schema,
                        max_output_tokens=_MAX_OUTPUT_TOKENS,
                        temperature=0,
                    ),
                )
                answer = response.text
                if not isinstance(answer, str) or not answer.strip():
                    raise ProviderError("gemini returned no usable text response.")
                return answer.strip()
            except APIError as exc:
                status = getattr(exc, "code", None)
                retryable = status is None or status in transient_statuses
                if not retryable or attempt == self.retries:
                    suffix = f"HTTP {status}" if status is not None else "a connection error"
                    raise ProviderError(f"gemini returned {suffix} from Vertex AI.") from None
                delay = max(0.25 * (2 ** attempt), _retry_after(getattr(exc.response, "headers", None)))
            except GoogleAuthError:
                raise ProviderError("Vertex AI rejected the configured Application Default Credentials.") from None
            except (TimeoutError, httpx2.TransportError, OSError):
                if attempt == self.retries:
                    raise ProviderError("Unable to reach gemini on Vertex AI before the request deadline.") from None
                delay = min(0.25 * (2 ** attempt), 1.0)
            finally:
                client.close()
            remaining = deadline - time.monotonic()
            if delay >= remaining:
                raise ProviderError("gemini could not retry within the configured Vertex AI deadline.")
            time.sleep(delay)
        raise ProviderError("gemini exceeded the configured Vertex AI deadline.")


def configured(name: str | None = None, model: str | None = None) -> Provider | None:
    name = (name or os.getenv("NEXUSTRACE_PROVIDER", "local")).lower()
    if name == "local":
        return None
    if name not in {*_KEYS, "gemini"}:
        raise ValueError("Choose local, openai, anthropic or gemini.")
    model = (model or os.getenv(f"NEXUSTRACE_{name.upper()}_MODEL")
             or os.getenv("NEXUSTRACE_MODEL", "")
             or (_DEFAULT_GEMINI_MODEL if name == "gemini" else ""))
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:-]{0,127}", model):
        raise ValueError("Set --model or NEXUSTRACE_MODEL to an accessible provider model ID.")
    if name == "gemini":
        project = os.getenv("NEXUSTRACE_VERTEX_PROJECT", "").strip()
        location = os.getenv("NEXUSTRACE_VERTEX_LOCATION", "").strip()
        if not project or not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project):
            raise ValueError("Set NEXUSTRACE_VERTEX_PROJECT to a valid Google Cloud project ID.")
        if not location or not re.fullmatch(r"[a-z0-9-]{1,63}", location):
            raise ValueError("Set NEXUSTRACE_VERTEX_LOCATION to a Vertex AI location such as global.")
        key = ""
    else:
        project = None
        location = None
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
    return Provider(name, model, key, timeout, retries, project, location)
