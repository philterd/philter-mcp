"""Unit tests for the Philter client and the redaction-report builder.

Uses httpx.MockTransport so no running Philter instance is required.
"""

from __future__ import annotations

import asyncio
import ssl
from pathlib import Path

import httpx
import pytest

from philter_mcp.client import PhilterClient, PhilterError
from philter_mcp.server import _report

DOCUMENT_ID = "7a906866-4fc9-44d6-9bc3-22728b93a602"

PHILTER_4_HEALTH = {"status": "UP", "applicationVersion": "4.0.2", "redactionPolicySchemaVersion": "1.3.0", "gitCommit": "06a5210"}

APPLIED_SPANS = [
    {
        "id": "c78fb69c",
        "characterStart": 0,
        "characterEnd": 17,
        "filterType": "NER_ENTITY",
        "confidence": 0.91,
        "text": "George Washington",
        "replacement": "{{{REDACTED-entity}}}",
        "ignored": False,
        "applied": True,
    },
    {
        "id": "f4556f62",
        "characterStart": 48,
        "characterEnd": 59,
        "filterType": "SSN",
        "confidence": 1,
        "text": "123-45-6789",
        "replacement": "{{{REDACTED-ssn}}}",
        "ignored": False,
        "applied": True,
    },
]

# Found by the phone number filter, but on the policy's ignore list.
IGNORED_SPAN = {
    "id": "9d2e0c1a",
    "characterStart": 66,
    "characterEnd": 74,
    "filterType": "PHONE_NUMBER",
    "confidence": 0.95,
    "text": "555-0100",
    "replacement": "555-0100",
    "ignored": True,
    "applied": False,
}

# A representative Philter 4.0 /api/explain response body. The spans
# deliberately include the original `text` values so we can assert they are
# stripped from tool output. identifiedSpans holds every span found, applied or
# ignored. The document id is not in the body: Philter sends it in the
# X-Document-Id header.
EXPLAIN_RESPONSE = {
    "filteredText": "{{{REDACTED-entity}}} was a patient and his ssn was {{{REDACTED-ssn}}}. Call 555-0100.",
    "context": "none",
    "explanation": {
        "appliedSpans": APPLIED_SPANS,
        "identifiedSpans": APPLIED_SPANS + [IGNORED_SPAN],
    },
}


def _explain_response() -> httpx.Response:
    return httpx.Response(200, json=EXPLAIN_RESPONSE, headers={"X-Document-Id": DOCUMENT_ID})


def _policies_page(request: httpx.Request, names: list[str]) -> httpx.Response:
    """Answer GET /api/policies the way Philter 4.0 does: one page and the total."""
    offset = int(request.url.params.get("offset", "0"))
    limit = int(request.url.params.get("limit", "25"))
    page = [{"name": name} for name in names[offset:offset + limit]]
    return httpx.Response(200, json={"policies": page, "total": len(names)})


def _handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/api/explain":
        return _explain_response()
    if path == "/api/policies":
        return _policies_page(request, ["default", "just-phone-numbers"])
    if path == "/api/policies/just-phone-numbers":
        return httpx.Response(200, json={"name": "just-phone-numbers", "identifiers": {}})
    if path == "/api/health":
        # Philter 4.0's health response.
        return httpx.Response(200, json=PHILTER_4_HEALTH)
    return httpx.Response(404, json={"error": "not found"})


def make_client(**kwargs) -> PhilterClient:
    return PhilterClient(
        base_url="http://philter.test",
        transport=httpx.MockTransport(_handler),
        **kwargs,
    )


def test_explain_returns_filtered_text():
    data = asyncio.run(make_client().explain("George Washington ... 123-45-6789"))
    assert data["filteredText"].startswith("{{{REDACTED")
    assert data["documentId"] == DOCUMENT_ID


def test_explain_document_id_is_none_without_the_header():
    # Philter 3.x sends no document id.
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=EXPLAIN_RESPONSE)

    client = PhilterClient(base_url="http://philter.test", transport=httpx.MockTransport(handler))
    assert asyncio.run(client.explain("hello"))["documentId"] is None


def test_explain_passes_policy_context_filename():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["params"] = dict(request.url.params)
        captured["body"] = request.content.decode("utf-8")
        return httpx.Response(200, json=EXPLAIN_RESPONSE)

    client = PhilterClient(base_url="http://philter.test", transport=httpx.MockTransport(handler))
    asyncio.run(client.explain("hello", policy="hipaa", context="ctx1", filename="notes.txt"))
    # Philter 4.0.0 /api/explain takes c, p, and filename (no document-id input).
    assert captured["params"] == {"p": "hipaa", "c": "ctx1", "filename": "notes.txt"}
    assert captured["body"] == "hello"


def test_default_policy_applied():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["params"] = dict(request.url.params)
        return httpx.Response(200, json=EXPLAIN_RESPONSE)

    client = PhilterClient(
        base_url="http://philter.test",
        default_policy="my-default",
        transport=httpx.MockTransport(handler),
    )
    asyncio.run(client.explain("hello"))
    assert captured["params"]["p"] == "my-default"


def test_api_key_sets_authorization_header():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json=["default"])

    client = PhilterClient(
        base_url="http://philter.test",
        api_key="secret-key",
        transport=httpx.MockTransport(handler),
    )
    asyncio.run(client.policies())
    # Philter 4.0 reads the key from "Authorization: Bearer <key>".
    assert captured["auth"] == "Bearer secret-key"


def test_api_key_with_bearer_scheme_is_not_doubled():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json=["default"])

    client = PhilterClient(
        base_url="http://philter.test",
        api_key="Bearer secret-key",
        transport=httpx.MockTransport(handler),
    )
    asyncio.run(client.policies())
    assert captured["auth"] == "Bearer secret-key"


def test_no_api_key_sends_no_authorization_header(monkeypatch):
    monkeypatch.delenv("PHILTER_API_KEY", raising=False)
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json=["default"])

    client = PhilterClient(base_url="http://philter.test", transport=httpx.MockTransport(handler))
    asyncio.run(client.policies())
    assert captured["auth"] is None


# --- TLS and base URL -----------------------------------------------------------

def test_default_base_url_is_https(monkeypatch):
    monkeypatch.delenv("PHILTER_BASE_URL", raising=False)
    assert PhilterClient().base_url == "https://localhost:8080"


def test_empty_base_url_falls_back_to_default(monkeypatch):
    monkeypatch.setenv("PHILTER_BASE_URL", "")
    assert PhilterClient().base_url == "https://localhost:8080"


def _write_ca(tmp_path):
    """A PEM CA bundle to trust (certifi's, which ships with httpx)."""
    import certifi

    path = tmp_path / "philter-ca.pem"
    path.write_bytes(Path(certifi.where()).read_bytes())
    return path


def test_ca_cert_from_environment_builds_ssl_context(monkeypatch, tmp_path):
    ca = _write_ca(tmp_path)
    monkeypatch.setenv("PHILTER_CA_CERT", str(ca))
    monkeypatch.delenv("PHILTER_VERIFY_SSL", raising=False)
    client = PhilterClient()
    assert client.ca_cert == str(ca)
    verify = client._verify()
    assert isinstance(verify, ssl.SSLContext)
    assert verify.verify_mode == ssl.CERT_REQUIRED
    assert verify.get_ca_certs(), "the given CA bundle should be loaded"


def test_ca_cert_unset_uses_system_trust(monkeypatch):
    monkeypatch.delenv("PHILTER_CA_CERT", raising=False)
    monkeypatch.delenv("PHILTER_VERIFY_SSL", raising=False)
    assert PhilterClient()._verify() is True


def test_empty_ca_cert_is_unset(monkeypatch):
    # docker-compose.yaml passes an empty PHILTER_CA_CERT when none is configured.
    monkeypatch.setenv("PHILTER_CA_CERT", "")
    monkeypatch.delenv("PHILTER_VERIFY_SSL", raising=False)
    client = PhilterClient()
    assert client.ca_cert is None
    assert client._verify() is True


def test_verify_ssl_false_overrides_ca_cert(monkeypatch, tmp_path):
    monkeypatch.setenv("PHILTER_CA_CERT", str(_write_ca(tmp_path)))
    monkeypatch.setenv("PHILTER_VERIFY_SSL", "false")
    assert PhilterClient()._verify() is False


def test_missing_ca_cert_raises_philter_error(tmp_path):
    client = PhilterClient(base_url="https://philter.test", ca_cert=str(tmp_path / "missing.pem"))
    with pytest.raises(PhilterError, match="PHILTER_CA_CERT"):
        asyncio.run(client.policies())


def test_ca_cert_is_passed_to_httpx(monkeypatch, tmp_path):
    captured = {}
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: captured.update(kwargs))
    PhilterClient(base_url="https://philter.test", ca_cert=str(_write_ca(tmp_path)))._client()
    assert isinstance(captured["verify"], ssl.SSLContext)


# --- get_policy URL encoding -----------------------------------------------------

def test_policy_name_is_url_encoded():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["raw_path"] = request.url.raw_path.decode("ascii")
        return httpx.Response(200, json={"name": "x"})

    client = PhilterClient(base_url="http://philter.test", transport=httpx.MockTransport(handler))
    asyncio.run(client.policy("team a/b?c#d"))
    assert captured["raw_path"] == "/api/policies/team%20a%2Fb%3Fc%23d"


def test_policies_and_policy_and_status():
    client = make_client()
    assert asyncio.run(client.policies()) == ["default", "just-phone-numbers"]
    assert asyncio.run(client.policy("just-phone-numbers"))["name"] == "just-phone-numbers"
    assert asyncio.run(client.status()) == PHILTER_4_HEALTH


def test_policies_reads_every_page():
    names = [f"policy-{i:03d}" for i in range(230)]
    requested = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append((request.url.params["offset"], request.url.params["limit"]))
        return _policies_page(request, names)

    client = PhilterClient(base_url="http://philter.test", transport=httpx.MockTransport(handler))
    assert asyncio.run(client.policies()) == names
    assert requested == [("0", "100"), ("100", "100"), ("200", "100")]


def test_policies_stops_at_an_empty_page():
    # A policy deleted while paging can leave fewer policies than the first total.
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params["offset"] == "0":
            return httpx.Response(200, json={"policies": [{"name": "default"}], "total": 2})
        return httpx.Response(200, json={"policies": [], "total": 1})

    client = PhilterClient(base_url="http://philter.test", transport=httpx.MockTransport(handler))
    assert asyncio.run(client.policies()) == ["default"]


def test_policies_entry_without_a_name_is_an_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"policies": [{"name": "default"}, {"description": "no name"}], "total": 2})

    client = PhilterClient(base_url="http://philter.test", transport=httpx.MockTransport(handler))
    with pytest.raises(PhilterError, match="without a name"):
        asyncio.run(client.policies())


def test_list_policies_tool_reports_an_entry_without_a_name():
    import philter_mcp.server as server

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"policies": [{"description": "no name"}], "total": 1})

    original = server.client
    server.client = PhilterClient(base_url="http://philter.test", transport=httpx.MockTransport(handler))
    try:
        result = asyncio.run(server.list_policies())
    finally:
        server.client = original
    assert "without a name" in result["error"]


def test_policies_accepts_a_philter_3_list():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=["default", "hipaa"])

    client = PhilterClient(base_url="http://philter.test", transport=httpx.MockTransport(handler))
    assert asyncio.run(client.policies()) == ["default", "hipaa"]


def test_http_error_raises_philter_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="boom")

    client = PhilterClient(base_url="http://philter.test", transport=httpx.MockTransport(handler))
    with pytest.raises(PhilterError) as info:
        asyncio.run(client.explain("hello"))
    assert info.value.status == 500
    assert info.value.reason is None


def test_philter_error_body_supplies_message_and_reason():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            json={"message": "The API key does not have the redact scope.", "reason": "missing_scope"},
        )

    client = PhilterClient(base_url="http://philter.test", transport=httpx.MockTransport(handler))
    with pytest.raises(PhilterError) as info:
        asyncio.run(client.explain("hello"))
    err = info.value
    assert err.status == 403
    assert err.message == "The API key does not have the redact scope."
    assert err.reason == "missing_scope"
    assert "The API key does not have the redact scope." in str(err)
    assert "missing_scope" in str(err)
    # Not httpx's generic "Client error '403 Forbidden' for url ..." text.
    assert "for url" not in str(err)
    assert err.to_dict() == {"error": str(err), "reason": "missing_scope", "status": 403}


def test_philter_error_includes_field():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"message": "Context does not exist.", "reason": "invalid_request", "field": "c"})

    client = PhilterClient(base_url="http://philter.test", transport=httpx.MockTransport(handler))
    with pytest.raises(PhilterError) as info:
        asyncio.run(client.explain("hello", context="missing"))
    assert info.value.to_dict()["field"] == "c"


def test_connection_error_raises_philter_error():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    client = PhilterClient(base_url="http://philter.test", transport=httpx.MockTransport(handler))
    with pytest.raises(PhilterError) as info:
        asyncio.run(client.policies())
    assert "connection refused" in str(info.value)
    assert info.value.to_dict() == {"error": str(info.value)}


def test_report_strips_original_text_by_default():
    report = _report(EXPLAIN_RESPONSE)
    assert report["redaction_count"] == 2
    assert report["redactions_by_type"] == {"NER_ENTITY": 1, "SSN": 1}
    for span in report["spans"]:
        assert "text" not in span, "original PII value must not be returned"
        assert span["filter_type"]
        assert span["replacement"]


def test_report_counts_ignored_spans_from_identified_spans():
    report = _report(EXPLAIN_RESPONSE)
    assert report["ignored_count"] == 1
    # The ignored span was not applied, so it is not reported as a redaction.
    assert [span["filter_type"] for span in report["spans"]] == ["NER_ENTITY", "SSN"]


def test_report_can_include_text_for_debugging():
    report = _report(EXPLAIN_RESPONSE, include_text=True)
    assert report["spans"][0]["text"] == "George Washington"


def test_status_calls_health_without_the_api_key():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append((request.url.path, request.headers.get("authorization")))
        return httpx.Response(200, json=PHILTER_4_HEALTH)

    client = PhilterClient(base_url="http://philter.test", api_key="secret-key", transport=httpx.MockTransport(handler))
    assert asyncio.run(client.status()) == PHILTER_4_HEALTH
    # /api/health is unauthenticated, so the key is neither needed nor sent.
    assert requests == [("/api/health", None)]


def test_status_returns_the_health_error_without_another_request():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        return httpx.Response(503, json={"message": "Philter is starting.", "reason": "service_unavailable"})

    client = PhilterClient(base_url="http://philter.test", transport=httpx.MockTransport(handler))
    with pytest.raises(PhilterError) as info:
        asyncio.run(client.status())
    assert info.value.reason == "service_unavailable"
    assert requests == ["/api/health"]


def test_status_when_philter_is_unreachable():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        raise httpx.ConnectError("connection refused")

    client = PhilterClient(base_url="http://philter.test", transport=httpx.MockTransport(handler))
    with pytest.raises(PhilterError):
        asyncio.run(client.status())
    assert requests == ["/api/health"]
