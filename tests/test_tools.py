"""Tool-level tests: exercise the MCP tools end to end with a mocked Philter.

These complement test_philter_mcp.py (which tests the client and report builder)
by calling the actual tool functions, asserting their response shape, the
privacy guarantee (no original PII in tool output), redact_file's branches, error
handling, and main()'s transport selection.
"""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

import philter_mcp
import philter_mcp.server as server
from philter_mcp.client import PhilterClient

# Raw PII values appear in appliedSpans.text; tool output must never contain them.
RAW_NAME = "George Washington"
RAW_SSN = "123-45-6789"

APPLIED_SPANS = [
    {
        "characterStart": 0,
        "characterEnd": 17,
        "filterType": "NER_ENTITY",
        "confidence": 0.91,
        "text": RAW_NAME,
        "replacement": "{{{REDACTED-entity}}}",
        "ignored": False,
        "applied": True,
    },
    {
        "characterStart": 48,
        "characterEnd": 59,
        "filterType": "SSN",
        "confidence": 1,
        "text": RAW_SSN,
        "replacement": "{{{REDACTED-ssn}}}",
        "ignored": False,
        "applied": True,
    },
]

# Philter 4.0 shape: identifiedSpans holds every span found, applied or ignored,
# and the document id is sent in the X-Document-Id header, not in the body.
EXPLAIN_RESPONSE = {
    "filteredText": "{{{REDACTED-entity}}} was a patient and his ssn was {{{REDACTED-ssn}}}. Call 555-0100.",
    "context": "none",
    "explanation": {
        "appliedSpans": APPLIED_SPANS,
        "identifiedSpans": APPLIED_SPANS + [
            {
                "characterStart": 66,
                "characterEnd": 74,
                "filterType": "PHONE_NUMBER",
                "confidence": 0.95,
                "text": "555-0100",
                "replacement": "555-0100",
                "ignored": True,
                "applied": False,
            },
        ],
    },
}


def _ok_handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/api/explain":
        return httpx.Response(200, json=EXPLAIN_RESPONSE, headers={"X-Document-Id": "doc-123"})
    if path == "/api/policies":
        return httpx.Response(
            200, json={"policies": [{"name": "default"}, {"name": "hipaa"}], "total": 2}
        )
    if path.startswith("/api/policies/"):
        return httpx.Response(200, json={"name": path.rsplit("/", 1)[-1], "identifiers": {}})
    if path == "/api/health":
        return httpx.Response(200, json={"status": "UP", "applicationVersion": "4.0.2"})
    return httpx.Response(404, json={"error": "not found"})


def _error_handler(request: httpx.Request) -> httpx.Response:
    return httpx.Response(503, text="unavailable")


def use_client(monkeypatch, handler):
    client = PhilterClient(base_url="http://philter.test", transport=httpx.MockTransport(handler))
    monkeypatch.setattr(server, "client", client)


def assert_no_raw_pii(result):
    blob = json.dumps(result)
    assert RAW_NAME not in blob, "tool output leaked an original name"
    assert RAW_SSN not in blob, "tool output leaked an original SSN"


# --- redact_text ---------------------------------------------------------------

def test_redact_text_returns_filtered_text_and_report(monkeypatch):
    use_client(monkeypatch, _ok_handler)
    result = asyncio.run(server.redact_text("George Washington ... 123-45-6789"))
    assert result["filtered_text"] == EXPLAIN_RESPONSE["filteredText"]
    assert result["document_id"] == "doc-123"
    assert result["redaction_count"] == 2
    assert result["redactions_by_type"] == {"NER_ENTITY": 1, "SSN": 1}
    assert result["ignored_count"] == 1


def test_redact_text_does_not_leak_pii(monkeypatch):
    use_client(monkeypatch, _ok_handler)
    result = asyncio.run(server.redact_text("George Washington ... 123-45-6789"))
    assert_no_raw_pii(result)


def test_redact_text_error_is_wrapped(monkeypatch):
    use_client(monkeypatch, _error_handler)
    result = asyncio.run(server.redact_text("hello"))
    assert "error" in result
    assert "filtered_text" not in result


def _missing_scope_handler(request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        403, json={"message": "The API key does not have the required scope.", "reason": "missing_scope"}
    )


@pytest.mark.parametrize(
    "call",
    [
        lambda: server.redact_text("hello"),
        lambda: server.explain_redactions("hello"),
        lambda: server.list_policies(),
        lambda: server.get_policy("default"),
        lambda: server.status(),
    ],
)
def test_tools_return_philter_message_and_reason(monkeypatch, call):
    use_client(monkeypatch, _missing_scope_handler)
    result = asyncio.run(call())
    assert "The API key does not have the required scope." in result["error"]
    assert result["reason"] == "missing_scope"
    assert result["status"] == 403


def test_redact_file_returns_philter_message_and_reason(monkeypatch, tmp_path):
    use_client(monkeypatch, _missing_scope_handler)
    f = tmp_path / "notes.txt"
    f.write_text("hello", encoding="utf-8")
    result = asyncio.run(server.redact_file(str(f)))
    assert result["reason"] == "missing_scope"


def test_missing_context_error_is_returned(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"message": "Context does not exist.", "reason": "invalid_request"})

    use_client(monkeypatch, handler)
    result = asyncio.run(server.redact_text("hello", context="nope"))
    assert "Context does not exist." in result["error"]
    assert result["reason"] == "invalid_request"


# --- redact_file ---------------------------------------------------------------

def test_redact_file_happy_path(monkeypatch, tmp_path):
    use_client(monkeypatch, _ok_handler)
    f = tmp_path / "ticket.txt"
    f.write_text("George Washington ... 123-45-6789", encoding="utf-8")
    result = asyncio.run(server.redact_file(str(f)))
    assert result["filtered_text"] == EXPLAIN_RESPONSE["filteredText"]
    assert result["path"] == str(f)
    assert result["document_id"] == "doc-123"
    assert result["redaction_count"] == 2
    assert_no_raw_pii(result)


def test_redact_file_not_found(monkeypatch, tmp_path):
    use_client(monkeypatch, _ok_handler)
    result = asyncio.run(server.redact_file(str(tmp_path / "missing.txt")))
    assert "error" in result
    assert "not found" in result["error"].lower()


def test_redact_file_rejects_binary(monkeypatch, tmp_path):
    use_client(monkeypatch, _ok_handler)
    f = tmp_path / "blob.bin"
    f.write_bytes(b"\xff\xfe\x00\x01not utf-8\x80")
    result = asyncio.run(server.redact_file(str(f)))
    assert "error" in result
    assert "utf-8" in result["error"].lower()


def test_redact_file_expands_home(monkeypatch, tmp_path):
    use_client(monkeypatch, _ok_handler)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))  # Windows
    (tmp_path / "notes.txt").write_text("data", encoding="utf-8")
    result = asyncio.run(server.redact_file("~/notes.txt"))
    assert result.get("filtered_text") == EXPLAIN_RESPONSE["filteredText"]


# --- read-only tools -----------------------------------------------------------

def test_list_policies(monkeypatch):
    use_client(monkeypatch, _ok_handler)
    assert asyncio.run(server.list_policies()) == {"policies": ["default", "hipaa"]}


def test_list_policies_error(monkeypatch):
    use_client(monkeypatch, _error_handler)
    assert "error" in asyncio.run(server.list_policies())


def test_get_policy(monkeypatch):
    use_client(monkeypatch, _ok_handler)
    assert asyncio.run(server.get_policy("hipaa"))["name"] == "hipaa"


# --- tool metadata ---------------------------------------------------------------

def _tools():
    return {t.name: t for t in asyncio.run(server.mcp.list_tools())}


def test_read_only_annotations():
    tools = _tools()
    assert {name for name, t in tools.items() if t.annotations.read_only_hint} == {
        "list_policies",
        "get_policy",
        "status",
    }
    # Philter records an explain call as a redaction in its audit log, so it is not read-only.
    assert tools["explain_redactions"].annotations.read_only_hint is False
    assert tools["explain_redactions"].annotations.destructive_hint is False


@pytest.mark.parametrize("name", ["redact_text", "redact_file"])
def test_context_description_says_it_must_exist(name):
    description = _tools()[name].input_schema["properties"]["context"]["description"]
    assert "already exists in Philter" in description
    assert "POST /api/contexts" in description


def test_status(monkeypatch):
    use_client(monkeypatch, _ok_handler)
    assert asyncio.run(server.status()) == {"status": "UP", "applicationVersion": "4.0.2"}


def test_status_reports_philter_3(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/status":
            return httpx.Response(200, text="healthy: 3.4.2")
        return httpx.Response(500, text="An unknown error has occurred.")

    use_client(monkeypatch, handler)
    assert asyncio.run(server.status()) == {"status": "healthy: 3.4.2"}


# --- explain_redactions --------------------------------------------------------

def test_explain_redactions_omits_text_by_default(monkeypatch):
    use_client(monkeypatch, _ok_handler)
    result = asyncio.run(server.explain_redactions("George Washington ... 123-45-6789"))
    assert result["redaction_count"] == 2
    assert result["ignored_count"] == 1
    assert result["document_id"] == "doc-123"
    assert_no_raw_pii(result)


def test_explain_redactions_can_include_text(monkeypatch):
    use_client(monkeypatch, _ok_handler)
    result = asyncio.run(server.explain_redactions("x", include_text=True))
    texts = [span.get("text") for span in result["spans"]]
    assert RAW_NAME in texts and RAW_SSN in texts


# --- main() transport selection ------------------------------------------------

def _capture_run(monkeypatch):
    """Record the keyword arguments main() passes to MCPServer.run()."""
    captured = {}
    monkeypatch.setattr(server.mcp, "run", lambda **kwargs: captured.update(kwargs))
    return captured


def test_main_runs_selected_transport_and_binding(monkeypatch):
    captured = _capture_run(monkeypatch)
    monkeypatch.setenv("PHILTER_MCP_TRANSPORT", "streamable-http")
    monkeypatch.setenv("PHILTER_MCP_HOST", "0.0.0.0")
    monkeypatch.setenv("PHILTER_MCP_PORT", "9191")
    server.main()
    assert captured == {"transport": "streamable-http", "host": "0.0.0.0", "port": 9191}


def test_main_binding_defaults_to_localhost(monkeypatch):
    captured = _capture_run(monkeypatch)
    monkeypatch.setenv("PHILTER_MCP_TRANSPORT", "sse")
    monkeypatch.delenv("PHILTER_MCP_HOST", raising=False)
    monkeypatch.delenv("PHILTER_MCP_PORT", raising=False)
    server.main()
    assert captured == {"transport": "sse", "host": "127.0.0.1", "port": 8000}


def test_main_defaults_to_stdio_on_invalid_transport(monkeypatch):
    captured = _capture_run(monkeypatch)
    monkeypatch.setenv("PHILTER_MCP_TRANSPORT", "bogus")
    server.main()
    # stdio has no listener, so no host or port is passed.
    assert captured == {"transport": "stdio"}


def test_main_defaults_to_stdio_when_unset(monkeypatch):
    captured = _capture_run(monkeypatch)
    monkeypatch.delenv("PHILTER_MCP_TRANSPORT", raising=False)
    server.main()
    assert captured == {"transport": "stdio"}


def test_health_returns_actuator_shaped_body():
    resp = asyncio.run(server.health(None))
    assert resp.status_code == 200
    assert resp.media_type == "application/json"
    body = json.loads(resp.body)
    assert body == {"status": "UP", "applicationVersion": philter_mcp.__version__}


def test_health_does_not_call_philter(monkeypatch):
    # Health is this server's own liveness, so a Philter outage must not affect it.
    def _fail():
        raise AssertionError("health must not call Philter")

    monkeypatch.setattr(server.client, "status", _fail)
    assert json.loads(asyncio.run(server.health(None)).body)["status"] == "UP"


@pytest.mark.parametrize("app_factory", ["streamable_http_app", "sse_app"])
def test_health_is_mounted_on_networked_transports(app_factory):
    app = getattr(server.mcp, app_factory)()
    assert "/health" in [getattr(route, "path", None) for route in app.routes]
