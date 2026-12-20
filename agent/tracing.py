"""OpenTelemetry → Langfuse (spec §12). Tracing is off when Langfuse keys are missing."""

from __future__ import annotations

import base64
import json
from typing import Any

from loguru import logger
from opentelemetry import trace

from agent.config import Settings

_tracing_ready = False

# The Pipecat Cloud base image runs a FastAPI server whose health checks (GET /readyz every few
# seconds) and request handling are auto-instrumented into the same tracer provider. Only spans
# from a call belong in Langfuse.
_DROP_SCOPES = ("opentelemetry.instrumentation", "fastapi", "starlette", "uvicorn", "httpx", "aiohttp")
_DROP_NAMES = ("GET ", "POST ", "HEAD ", "fastapi.", "http ")


def keep_span(span) -> bool:
    scope = getattr(getattr(span, "instrumentation_scope", None), "name", "") or ""
    name = span.name or ""
    return not (scope.startswith(_DROP_SCOPES) or name.startswith(_DROP_NAMES))


class CallOnlyExporter:
    """Wraps an exporter and forwards only call spans."""

    def __init__(self, inner):
        self.inner = inner

    def export(self, spans):
        from opentelemetry.sdk.trace.export import SpanExportResult

        kept = [s for s in spans if keep_span(s)]
        return self.inner.export(kept) if kept else SpanExportResult.SUCCESS

    def shutdown(self):
        return self.inner.shutdown()

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return self.inner.force_flush(timeout_millis)


def setup(settings: Settings) -> bool:
    global _tracing_ready
    if _tracing_ready:
        return True
    if not settings.tracing_enabled:
        logger.info("tracing off (no Langfuse keys)")
        return False
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from pipecat.utils.tracing.setup import setup_tracing

    auth = base64.b64encode(f"{settings.langfuse_public_key}:{settings.langfuse_secret_key}".encode()).decode()
    exporter = OTLPSpanExporter(
        endpoint=f"{settings.langfuse_base_url.rstrip('/')}/api/public/otel/v1/traces",
        headers={"Authorization": f"Basic {auth}"},
    )
    _tracing_ready = bool(setup_tracing(service_name="cedric-voice-agent", exporter=CallOnlyExporter(exporter)))
    return _tracing_ready


def flush() -> None:
    provider = trace.get_tracer_provider()
    if hasattr(provider, "force_flush"):
        provider.force_flush(5000)


class ToolTracer:
    """Our own spans for browser actions and guard blocks, beside Pipecat's turn spans."""

    def __init__(self, call_id: str):
        self.call_id = call_id
        self.tracer = trace.get_tracer("cedric.agent")

    def tool_span(self, name: str, args: dict[str, Any], result: dict[str, Any]) -> None:
        with self.tracer.start_as_current_span(f"tool.{name}") as span:
            span.set_attribute("call.id", self.call_id)
            span.set_attribute("tool.args", json.dumps(args, default=str)[:1000])
            span.set_attribute("tool.ok", bool(result.get("ok")))
            span.set_attribute("tool.duration_ms", int(result.get("duration_ms", 0)))
            facts = {k: v for k, v in result.items() if k not in ("state",)}
            span.set_attribute("tool.result", json.dumps(facts, default=str)[:2000])
            span.set_attribute("tool.state", str(result.get("state", ""))[:1000])

    def event(self, name: str, **attrs: Any) -> None:
        with self.tracer.start_as_current_span(name) as span:
            span.set_attribute("call.id", self.call_id)
            for k, v in attrs.items():
                span.set_attribute(k, v if isinstance(v, (str, int, float, bool)) else json.dumps(v, default=str)[:2000])
