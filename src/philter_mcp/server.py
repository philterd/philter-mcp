"""philter-mcp MCP server.

Exposes Philter's redaction as MCP tools for agents that run on locally hosted
models, so an agent can redact PII/PHI in what it sends out (messages, documents,
calls to other tools and APIs) before it leaves the machine.

Privacy note: the model writes each tool call's arguments, so text passed to
redact_text is already in its context; with a cloud-hosted model it has already
reached the provider. The tools do not keep text from the model. What they do is
leave the original values out of their results: the redaction report contains
filter types, character positions, confidence, and the replacement token, but
not the matched text. ``explain_redactions`` can opt in to returning matched
values for policy debugging via ``include_text=True``.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated, Any, Optional

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import __version__
from .client import PhilterClient, PhilterError

mcp = MCPServer("philter-mcp", version=__version__)
client = PhilterClient()

CONTEXT_DESCRIPTION = (
    "Name of a context that already exists in Philter (created with POST /api/contexts); "
    "Philter refuses a context that does not exist. Calls that share a context get "
    "consistent pseudonymization: the same value maps to the same replacement. Omit it "
    "to redact without a context."
)
Context = Annotated[Optional[str], Field(description=CONTEXT_DESCRIPTION)]


def _report(explain_json: dict[str, Any], include_text: bool = False) -> dict[str, Any]:
    """Build a privacy-safe redaction report from a Philter explain response.

    By default the matched (original) text is omitted so it never reaches the
    model. Set ``include_text=True`` only for local policy debugging.
    """
    explanation = explain_json.get("explanation") or {}
    spans = explanation.get("appliedSpans") or []
    # identifiedSpans holds every span Philter found, each flagged applied or ignored.
    identified = explanation.get("identifiedSpans") or []
    by_type: dict[str, int] = {}
    out: list[dict[str, Any]] = []
    for span in spans:
        filter_type = span.get("filterType")
        by_type[filter_type] = by_type.get(filter_type, 0) + 1
        entry: dict[str, Any] = {
            "filter_type": filter_type,
            "character_start": span.get("characterStart"),
            "character_end": span.get("characterEnd"),
            "confidence": span.get("confidence"),
            "replacement": span.get("replacement"),
            "ignored": span.get("ignored", False),
        }
        if include_text:
            entry["text"] = span.get("text")
        out.append(entry)
    return {
        "redaction_count": len(out),
        "redactions_by_type": by_type,
        "ignored_count": sum(1 for span in identified if span.get("ignored")),
        "spans": out,
    }


@mcp.tool(
    annotations=ToolAnnotations(
        title="Redact text",
        readOnlyHint=False,
        destructiveHint=False,
        openWorldHint=True,
    )
)
async def redact_text(
    text: str,
    policy: Optional[str] = None,
    context: Context = None,
    filename: Optional[str] = None,
) -> dict[str, Any]:
    """Redact PII and PHI from a string using Philter.

    Returns the redacted text plus a report of what was redacted (filter types,
    positions, confidence) WITHOUT the original sensitive values. Use it on text
    that may contain personal data before sending it onward, such as in a message,
    ticket, document, or call to another tool or API. The text passed here is
    already in your context, so this does not keep it from the model.

    Args:
        text: The text to redact.
        policy: Name of the Philter policy to apply. Falls back to PHILTER_DEFAULT_POLICY,
            then to Philter's own default policy.
        context: Name of an existing Philter context, for consistent pseudonymization
            across calls. Philter refuses a context that does not exist.
        filename: Optional document name recorded by Philter for traceability.
    """
    try:
        data = await client.explain(text, policy=policy, context=context, filename=filename)
    except PhilterError as exc:
        return exc.to_dict()
    return {
        "filtered_text": data.get("filteredText"),
        "document_id": data.get("documentId"),
        "context": data.get("context"),
        **_report(data),
    }


@mcp.tool(
    annotations=ToolAnnotations(
        title="Redact file",
        readOnlyHint=False,
        destructiveHint=False,
        openWorldHint=True,
    )
)
async def redact_file(
    path: str,
    policy: Optional[str] = None,
    context: Context = None,
) -> dict[str, Any]:
    """Redact PII and PHI from a UTF-8 text file (logs, CSV exports, tickets, transcripts).

    Reads the file locally, sends its contents to Philter, and returns the
    redacted content plus a redaction report (no original sensitive values). Only
    the path passes through you, so prefer this to reading the file and calling
    redact_text. The file on disk is not modified. PDF and other binary files are not supported in
    this version. The file's name is passed to Philter as the document filename.

    Args:
        path: Path to a UTF-8 text file to redact.
        policy: Name of the Philter policy to apply.
        context: Name of an existing Philter context, for consistent pseudonymization
            across calls. Philter refuses a context that does not exist.
    """
    file_path = Path(path).expanduser()
    if not file_path.is_file():
        return {"error": f"File not found: {file_path}"}
    try:
        text = file_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return {
            "error": (
                f"{file_path} is not a UTF-8 text file. PDF and binary redaction is "
                "not supported in this version."
            )
        }
    try:
        data = await client.explain(text, policy=policy, context=context, filename=file_path.name)
    except PhilterError as exc:
        return exc.to_dict()
    return {
        "path": str(file_path),
        "filtered_text": data.get("filteredText"),
        "document_id": data.get("documentId"),
        "context": data.get("context"),
        **_report(data),
    }


@mcp.tool(
    annotations=ToolAnnotations(title="List policies", readOnlyHint=True, openWorldHint=True)
)
async def list_policies() -> Any:
    """List the names of the redaction policies available on the connected Philter instance."""
    try:
        return {"policies": await client.policies()}
    except PhilterError as exc:
        return exc.to_dict()


@mcp.tool(
    annotations=ToolAnnotations(title="Get policy", readOnlyHint=True, openWorldHint=True)
)
async def get_policy(name: str) -> Any:
    """Return the JSON definition of a single Philter policy.

    Args:
        name: The policy name (as returned by list_policies).
    """
    try:
        return await client.policy(name)
    except PhilterError as exc:
        return exc.to_dict()


# Not read-only: Philter runs a full redaction for /api/explain and records it in its audit log.
@mcp.tool(
    annotations=ToolAnnotations(
        title="Explain redactions",
        readOnlyHint=False,
        destructiveHint=False,
        openWorldHint=True,
    )
)
async def explain_redactions(
    text: str,
    policy: Optional[str] = None,
    include_text: bool = False,
) -> dict[str, Any]:
    """Debug a policy: show what Philter redacts in a text and why.

    Returns each detection's filter type, character position, confidence, and
    replacement token. Philter records the call as a redaction, as it does for
    redact_text. The original matched values are omitted by default so they
    do not enter the model context.

    Args:
        text: The text to analyze.
        policy: Name of the Philter policy to apply.
        include_text: When true, also return the matched sensitive values. This
            exposes the original PII/PHI to the model, so use only for local debugging.
    """
    try:
        data = await client.explain(text, policy=policy)
    except PhilterError as exc:
        return exc.to_dict()
    report = _report(data, include_text=include_text)
    report["context"] = data.get("context")
    report["document_id"] = data.get("documentId")
    return report


@mcp.tool(
    annotations=ToolAnnotations(title="Philter status", readOnlyHint=True, openWorldHint=True)
)
async def status() -> Any:
    """Return the health of the connected Philter instance, as Philter reports it.

    Confirms the server can reach Philter. It does not check PHILTER_API_KEY: a tool
    returning invalid_credentials or missing_scope points at the key instead.
    """
    try:
        return await client.status()
    except PhilterError as exc:
        return exc.to_dict()


@mcp.custom_route("/health", methods=["GET"])
async def health(request: Request) -> JSONResponse:
    """Health of this MCP server, shaped like Spring Boot Actuator's /health.

    Served only by the networked transports (streamable-http and sse); stdio has
    no listener. The route is unauthenticated, as health checks are meant to be.

    It reports only this server's own state and does not probe Philter, so a
    Philter outage cannot make an orchestrator restart a healthy MCP server. Use
    the ``status`` tool for the backend's health.
    """
    return JSONResponse({"status": "UP", "applicationVersion": __version__})


def main() -> None:
    """Console-script entry point.

    Transport is selected by ``PHILTER_MCP_TRANSPORT`` (default ``stdio`` for
    desktop and IDE clients). Set it to ``streamable-http`` or ``sse`` for hosted or
    containerized use; the bind address and port then come from ``PHILTER_MCP_HOST``
    and ``PHILTER_MCP_PORT``.
    """
    transport = os.environ.get("PHILTER_MCP_TRANSPORT", "stdio").strip().lower()
    if transport not in ("stdio", "sse", "streamable-http"):
        transport = "stdio"
    if transport == "stdio":
        mcp.run(transport=transport)
        return
    # Bind address and port belong to the networked transports only, and are
    # passed to run() rather than set on the server. Containers need 0.0.0.0 to be
    # reachable from outside; default to localhost otherwise.
    mcp.run(
        transport=transport,
        host=os.environ.get("PHILTER_MCP_HOST", "127.0.0.1"),
        port=int(os.environ.get("PHILTER_MCP_PORT", "8000")),
    )


if __name__ == "__main__":
    main()
