from types import SimpleNamespace as NS

from agent.tracing import CallOnlyExporter, keep_span


def span(name, scope="pipecat"):
    return NS(name=name, instrumentation_scope=NS(name=scope))


def test_health_checks_and_fastapi_dropped():
    assert not keep_span(span("GET /readyz", "opentelemetry.instrumentation.fastapi"))
    assert not keep_span(span("fastapi.endpoint"))
    assert not keep_span(span("GET /livez"))


def test_call_spans_kept():
    for n in ("conversation", "turn", "llm", "tts", "stt", "tool.fill_form", "call.outcome"):
        assert keep_span(span(n, "cedric.agent" if "." in n else "pipecat"))


def test_exporter_forwards_only_kept():
    sent = []
    inner = NS(export=lambda spans: sent.extend(spans) or 0, shutdown=lambda: None, force_flush=lambda t: True)
    CallOnlyExporter(inner).export([span("GET /readyz"), span("turn")])
    assert [s.name for s in sent] == ["turn"]
