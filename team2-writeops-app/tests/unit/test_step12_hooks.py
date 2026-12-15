"""Step 12: Team 4 classifier client + Langfuse tracing helpers (no server needed)."""

import inspect
from types import SimpleNamespace

import httpx
import pytest

from agent import tracing
from app.services import classifier


@pytest.fixture(autouse=True)
def classifier_url(monkeypatch):
    """conftest.py empties CLASSIFIER_URL; here the HTTP calls are fake, so give it an address."""
    monkeypatch.setattr(classifier, "get_settings", lambda: SimpleNamespace(
        classifier_url="http://classifier:8080", classifier_timeout_seconds=0.5))


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_classifier_returns_known_tags_only():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/classify"
        return httpx.Response(200, json=[
            {"label": "factual_error", "confidence": 0.81, "model_version": "3"},
            {"label": "not-in-taxonomy", "confidence": 0.5, "model_version": "3"}])

    tags = await classifier.suggest_tags("five countries", "four countries", client=_client(handler))
    assert tags == [{"label": "factual_error", "confidence": 0.81, "model_version": "3"}]


async def test_classifier_down_or_slow_gives_no_tags():
    def down(request):
        raise httpx.ConnectError("refused")

    def slow(request):
        raise httpx.ReadTimeout("500 ms passed")

    assert await classifier.suggest_tags("a", "b", client=_client(down)) == []
    assert await classifier.suggest_tags("a", "b", client=_client(slow)) == []
    assert await classifier.suggest_tags("a", "b",
                                         client=_client(lambda r: httpx.Response(503))) == []


async def test_classifier_not_called_when_nothing_changed():
    def handler(request):
        raise AssertionError("must not be called")

    assert await classifier.suggest_tags("same text", "same text ", client=_client(handler)) == []
    assert await classifier.suggest_tags(None, "text", client=_client(handler)) == []


def test_trace_id_is_the_execution_id():
    """T2-AC4 / Team 3: execution_id IS the Langfuse trace id (32 hex chars)."""
    eid = "0f8b3c6e9a2d4e1f8b7c6d5e4f3a2b1c"
    assert tracing.trace_id_for(eid) == eid
    other = tracing.trace_id_for("execution-001")       # not hex: a stable id derived from it
    assert len(other) == 32 and other == tracing.trace_id_for("execution-001")


async def test_traced_node_keeps_the_signature_langgraph_needs():
    """LangGraph reads the node's signature to pass `runtime`: the wrapper must keep it."""
    async def write(state, runtime):
        return {"draft": state["x"] + runtime}

    wrapped = tracing.traced_node("write", write)
    assert list(inspect.signature(wrapped).parameters) == ["state", "runtime"]
    assert inspect.iscoroutinefunction(wrapped)
    assert await wrapped({"x": "a"}, runtime="b") == {"draft": "ab"}   # tracing off: same result


def test_generation_is_a_noop_when_tracing_is_off():
    gen = tracing.start_generation("writer", [{"role": "user", "content": "hi"}])
    gen.done("text", call=None)       # no Langfuse client -> nothing happens, no error
    gen.failed(RuntimeError("x"))
