"""Local FastAPI service for evidence retrieval and investigation."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import ipaddress
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
from typing import Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware import Middleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from . import store
from .graph import DEFAULT_GRAPH
from .investigation import Investigator
from .pipeline import inspect as inspect_original
from .providers import Provider, ProviderError, configured
from .retrieval import DEFAULT_INDEX, DEFAULT_MODELS, retrieve
from .retrieval.search import Filters


_MAX_BODY_BYTES = 64 * 1024
_MAX_PROVIDER_SERVICES = 8
_EVIDENCE_ID = re.compile(r"ev_[0-9a-f]{64}\Z")
_SOURCE_TYPES = {"document", "email", "log", "slack", "sql", "attachment",
                 "slack_user", "slack_channel", "dataset_readme"}

def _loopback(host):
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class LocalRequestGuard:
    """Validate browser request authority and bound concurrent local work."""

    def __init__(self, app):
        self.app = app
        self.slots = threading.BoundedSemaphore(4)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = scope.get("headers", [])
        hosts = [v for k, v in headers if k == b"host"]
        origins = [v for k, v in headers if k == b"origin"]
        try:
            authority = urlsplit("//" + hosts[0].decode("ascii")) if len(hosts) == 1 else None
            valid = (authority is not None and _loopback(authority.hostname)
                     and not any((authority.username, authority.path, authority.query, authority.fragment)))
        except (ValueError, UnicodeError):
            valid = False
        if not valid:
            await JSONResponse({"detail": "A loopback Host header is required."}, 400)(scope, receive, send)
            return
        expected = {b"http://" + hosts[0].lower(), b"https://" + hosts[0].lower()}
        if origins and (len(origins) != 1 or origins[0].lower() not in expected):
            await JSONResponse({"detail": "Cross-origin requests are unavailable."}, 403)(scope, receive, send)
            return
        if not self.slots.acquire(blocking=False):
            await JSONResponse({"detail": "The local service is busy."}, 503)(scope, receive, send)
            return
        try:
            await self.app(scope, receive, send)
        finally:
            self.slots.release()


class RequestBodyLimit:
    def __init__(self, app, maximum: int = _MAX_BODY_BYTES):
        self.app = app
        self.maximum = maximum

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        content_length = next((value for name, value in scope.get("headers", [])
                               if name.lower() == b"content-length"), None)
        if content_length is not None:
            try:
                length = int(content_length)
                if length < 0:
                    raise ValueError("negative length")
                if length > self.maximum:
                    await JSONResponse(status_code=413, content={"detail": "Request body exceeds 64 KiB."})(
                        scope, receive, send
                    )
                    return
            except ValueError:
                await JSONResponse(status_code=400, content={"detail": "Invalid Content-Length header."})(
                    scope, receive, send
                )
                return
        messages = []
        size = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] == "http.request":
                size += len(message.get("body", b""))
                if size > self.maximum:
                    await JSONResponse(status_code=413, content={"detail": "Request body exceeds 64 KiB."})(
                        scope, receive, send
                    )
                    return
                messages.append(message)
                if not message.get("more_body", False):
                    break
        position = 0

        async def replay():
            nonlocal position
            if position < len(messages):
                message = messages[position]
                position += 1
                return message
            return await receive()

        await self.app(scope, replay, send)


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=2000)
    provider: Literal["local", "openai", "anthropic", "gemini"] | None = None
    model: str | None = Field(default=None, max_length=128)
    offline_fallback: bool = False


class AskRequest(_Request):
    mode: Literal["quick", "deep", "case_report"] = "quick"


class InvestigationRequest(_Request):
    mode: Literal["deep", "case_report"] = "deep"


class EvidenceSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=2000)
    source_type: str | None = None
    limit: int = Field(default=10, ge=1, le=30)


class GraphRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: str = Field(min_length=1, max_length=240)
    by_id: bool = False
    predicate: str | None = Field(default=None, max_length=80)


class AnalyticsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sql: str = Field(min_length=1, max_length=8192)
    params: list[str | int | float | None] = Field(default_factory=list, max_length=128)
    limit: int = Field(default=50, ge=1, le=100)


class ProviderCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Literal["openai", "anthropic", "gemini"]


@dataclass(frozen=True)
class ApiConfig:
    store_path: Path = Path(os.getenv("NEXUSTRACE_STORE", "data/indexes/evidence.sqlite3"))
    dataset_path: Path = Path(os.getenv("NEXUSTRACE_DATASET", "data/raw/mwi_dataset"))
    index_path: Path = Path(os.getenv("NEXUSTRACE_INDEX", str(DEFAULT_INDEX)))
    model_dir: Path = Path(os.getenv("NEXUSTRACE_MODELS", str(DEFAULT_MODELS)))
    graph_path: Path = Path(os.getenv("NEXUSTRACE_GRAPH", str(DEFAULT_GRAPH)))
    timeout_seconds: float = float(os.getenv("NEXUSTRACE_INVESTIGATION_TIMEOUT", "90"))
    max_iterations: int = int(os.getenv("NEXUSTRACE_INVESTIGATION_ITERATIONS", "5"))
    max_tool_calls: int = int(os.getenv("NEXUSTRACE_INVESTIGATION_TOOL_BUDGET", "24"))


def _new_investigator(config: ApiConfig, provider: Provider | None) -> Investigator:
    return Investigator(
        config.store_path, index_path=config.index_path, model_dir=config.model_dir,
        graph_path=config.graph_path, provider=provider, max_iterations=config.max_iterations,
        max_tool_calls=config.max_tool_calls, timeout_seconds=config.timeout_seconds,
    )


def create_app(config: ApiConfig | None = None, investigator: Investigator | None = None) -> FastAPI:
    settings = config or ApiConfig()
    provider_configuration_warning = None
    try:
        default_provider = configured()
    except ValueError as exc:
        default_provider = None
        provider_configuration_warning = str(exc)
    default_service = investigator or _new_investigator(settings, default_provider)
    services: OrderedDict[tuple[str, str | None], Investigator] = OrderedDict()
    services_lock = threading.Lock()
    app = FastAPI(title="NexusTrace Evidence API", version="0.3.0",
                  middleware=[Middleware(LocalRequestGuard), Middleware(RequestBodyLimit)])

    def service_for(provider_name: str | None, model: str | None) -> Investigator:
        if provider_name is None and model is None:
            return default_service
        if model and (provider_name == "local" or (provider_name is None and default_provider is None)):
            raise HTTPException(status_code=422, detail="A model ID requires a hosted provider.")
        try:
            selected = configured(provider_name or (default_provider.name if default_provider else None), model)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if (selected is None and default_provider is None) or (
            selected is not None and default_provider is not None
            and (selected.name, selected.model) == (default_provider.name, default_provider.model)
        ):
            return default_service
        identity = (selected.name if selected else "local", selected.model if selected else None)
        with services_lock:
            if identity in services:
                services.move_to_end(identity)
            else:
                services[identity] = _new_investigator(settings, selected)
                while len(services) > _MAX_PROVIDER_SERVICES:
                    services.popitem(last=False)
            return services[identity]

    def run_question(request: _Request, mode: str):
        requested = request.provider or (default_provider.name if default_provider else "local")
        try:
            try:
                service = service_for(request.provider, request.model)
                result = service.run(request.question, mode=mode)
                return {"provider_requested": requested, "provider_used": requested, **result}
            except (ProviderError, HTTPException) as exc:
                if not request.offline_fallback or requested == "local":
                    if isinstance(exc, HTTPException):
                        raise
                    raise HTTPException(status_code=502, detail=str(exc)) from exc
                local = service_for("local", None)
                result = local.run(request.question, mode=mode)
                message = exc.detail if isinstance(exc, HTTPException) else str(exc)
                return {**result, "provider_requested": requested, "provider_used": "local", "provider_warning": message}
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except (OSError, sqlite3.Error) as exc:
            raise HTTPException(status_code=503, detail="The local evidence service is unavailable.") from exc

    @app.get("/health")
    def health():
        try:
            with store.open_store(settings.store_path) as conn:
                manifest = store.manifest_for(conn)
                try:
                    from .retrieval.index import attach
                    attach(conn, settings.index_path, manifest)
                    semantic_ready = True
                except (OSError, ValueError, sqlite3.Error):
                    semantic_ready = False
            graph_ready = False
            if settings.graph_path.is_file():
                from . import graph

                try:
                    with graph.open_graph(settings.store_path, settings.graph_path):
                        graph_ready = True
                except (OSError, ValueError, sqlite3.Error):
                    graph_ready = False
            return {
                "status": "ok" if semantic_ready and graph_ready else "degraded",
                "dataset_revision": manifest["dataset_revision"],
                "semantic_index_available": semantic_ready,
                "graph_index_available": graph_ready,
                "provider": default_provider.name if default_provider else "local",
                "provider_model": default_provider.model if default_provider else None,
                "provider_configuration_warning": provider_configuration_warning,
            }
        except (OSError, ValueError, sqlite3.Error) as exc:
            raise HTTPException(status_code=503, detail="Evidence snapshot is unavailable.") from exc

    @app.post("/api/ask")
    def ask_endpoint(request: AskRequest):
        return run_question(request, request.mode)

    @app.post("/api/investigations")
    def investigate_endpoint(request: InvestigationRequest):
        return run_question(request, request.mode)

    @app.get("/api/providers")
    def provider_options():
        options = [{"name": "local", "available": True, "model": None}]
        for name in ("openai", "anthropic", "gemini"):
            try:
                option = configured(name)
                options.append({"name": name, "available": True, "model": option.model})
            except ValueError as exc:
                options.append({"name": name, "available": False, "model": None, "detail": str(exc)})
        return {"options": options, "default": default_provider.name if default_provider else "local",
                "warning": provider_configuration_warning}

    @app.post("/api/providers/check")
    def provider_check(request: ProviderCheck):
        try:
            provider = configured(request.provider)
            provider.probe()
            return {"name": provider.name, "model": provider.model, "access": "confirmed"}
        except ProviderError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/graph/neighborhood")
    def graph_neighborhood(request: GraphRequest):
        from . import graph

        if not request.value.strip():
            raise HTTPException(status_code=422, detail="Enter an entity name or identifier.")
        try:
            with graph.open_graph(settings.store_path, settings.graph_path) as conn:
                return graph.neighborhood(conn, request.value, by_id=request.by_id, predicate=request.predicate)
        except (OSError, ValueError, sqlite3.Error) as exc:
            raise HTTPException(status_code=503, detail="The revision-bound local entity graph is unavailable.") from exc

    @app.get("/api/analytics/schema")
    def analytics_schema():
        from . import analytics

        try:
            return analytics.schema(settings.store_path)
        except (OSError, ValueError, sqlite3.Error) as exc:
            raise HTTPException(status_code=503, detail="The local analytics catalog is unavailable.") from exc

    @app.post("/api/analytics/query")
    def analytics_query(request: AnalyticsRequest):
        from . import analytics

        try:
            return analytics.query(settings.store_path, request.sql, request.params, limit=request.limit)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except (OSError, sqlite3.Error) as exc:
            raise HTTPException(status_code=503, detail="The local analytics service is unavailable.") from exc

    @app.get("/api/stats")
    def evidence_stats():
        try:
            with store.open_store(settings.store_path) as conn:
                manifest = store.manifest_for(conn)
                totals = manifest["totals"]
                sources = [dict(row) for row in conn.execute(
                    "SELECT source_type, count(*) AS records, count(DISTINCT source_path) AS files "
                    "FROM evidence GROUP BY source_type ORDER BY source_type"
                )]
                return {
                    "dataset_revision": manifest["dataset_revision"],
                    "indexed_records": totals["indexed"],
                    "source_files": totals.get("files", sum(source["files"] for source in sources)),
                    "identifier_links": totals["identifier_links"],
                    "sources": sources,
                }
        except (OSError, ValueError, sqlite3.Error) as exc:
            raise HTTPException(status_code=503, detail="Evidence snapshot is unavailable.") from exc

    @app.post("/api/evidence/search")
    def evidence_search(request: EvidenceSearchRequest):
        if request.source_type is not None and request.source_type not in _SOURCE_TYPES:
            raise HTTPException(status_code=422, detail="Unknown evidence source type.")
        try:
            hits = retrieve(
                settings.store_path, request.query, index_path=settings.index_path,
                model_dir=settings.model_dir, limit=request.limit,
                filters=Filters(source_type=request.source_type) if request.source_type else None,
            )
            return {"hits": hits}
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except (OSError, sqlite3.Error) as exc:
            raise HTTPException(status_code=503, detail="The local evidence service is unavailable.") from exc

    @app.get("/api/evidence/{evidence_id}")
    def evidence_get(evidence_id: str, max_chars: int = Query(default=8000, ge=1, le=8000),
                     include_fields: bool = False):
        if not _EVIDENCE_ID.fullmatch(evidence_id):
            raise HTTPException(status_code=404, detail="Evidence ID not found.")
        try:
            with store.open_store(settings.store_path) as conn:
                row = conn.execute(
                    "SELECT evidence_id,source_type,source_path,source_id,locator,citation,timestamp_utc,text,"
                    "timestamp_raw,metadata "
                    "FROM evidence WHERE evidence_id=?", (evidence_id,)
                ).fetchone()
                if row is None:
                    raise HTTPException(status_code=404, detail="Evidence ID not found.")
                item = dict(row)
                item["locator"] = json.loads(item["locator"])
                text = item.pop("text")
                timestamp_raw = item.pop("timestamp_raw")
                metadata = item.pop("metadata")
                item["original_verified"] = settings.dataset_path.is_dir()
                if item["original_verified"]:
                    original = inspect_original(settings.dataset_path, conn, evidence_id)
                    text = original["text"]
                    item["source_sha256"] = original["source_sha256"]
                else:
                    item["source_verification"] = "Original dataset is unavailable; excerpt is from the bound index."
                if include_fields:
                    metadata = json.loads(metadata)
                    item["timestamp_raw"] = timestamp_raw
                    item["fields"] = next((metadata[key] for key in ("row", "raw", "fields")
                                           if key in metadata), {})
                item["excerpt"] = text[:max_chars]
                item["truncated"] = len(text) > max_chars
                item["dataset_revision"] = store.manifest_for(conn)["dataset_revision"]
                return item
        except HTTPException:
            raise
        except (OSError, ValueError, sqlite3.Error) as exc:
            raise HTTPException(status_code=503, detail="The local evidence service is unavailable.") from exc

    return app


def register(subparsers):
    parser = subparsers.add_parser("serve", help="Run the local evidence and investigation API")
    parser.add_argument("--host", default=os.getenv("NEXUSTRACE_API_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("NEXUSTRACE_API_PORT", "8000")))
    parser.set_defaults(phase2_handler=run)


def run(args):
    if not 1 <= args.port <= 65535:
        raise ValueError("Port must be between 1 and 65535.")
    if len(args.host) > 255 or not args.host.strip():
        raise ValueError("Host must be a non-empty hostname or IP address.")
    if not _loopback(args.host.casefold()):
        raise ValueError("The unauthenticated evidence API may bind only to a loopback address.")
    import uvicorn

    uvicorn.run(create_app(), host=args.host, port=args.port, log_level="info", proxy_headers=False)
    return {"status": "stopped"}
