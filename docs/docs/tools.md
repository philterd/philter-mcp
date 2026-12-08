# Tools

Six tools. The three read-only ones are marked as such so clients can allow them without
prompting. `explain_redactions` is not marked read-only, because Philter runs each call as a
redaction and records it in its audit log.

| Tool | Read-only | API key scope | Purpose |
|------|-----------|---------------|---------|
| `redact_text` | no | `redact` | Redact PII and PHI from a string. |
| `redact_file` | no | `redact` | Redact a UTF-8 text file. |
| `explain_redactions` | no | `redact` | Show what a policy redacts and why. |
| `list_policies` | yes | `policies:read` | Policy names available on the Philter instance. |
| `get_policy` | yes | `policies:read` | A policy's JSON definition. |
| `status` | yes | none (no key sent) | Health of the connected Philter instance. |

See [Configuration](configuration.md#api-key-and-scopes) for the API key.

## Errors

Every tool returns an error object rather than raising when a call fails:

```json
{
  "error": "Philter policies request failed: This API key does not have the 'policies:read' scope. (missing_scope, HTTP 403)",
  "reason": "missing_scope",
  "status": 403
}
```

When Philter refuses a request, `error` carries Philter's own message, `reason` its stable
code (for example `missing_scope`, `invalid_credentials`, or `invalid_request`), `status`
the HTTP status, and `field` the offending request field when Philter names one. When
Philter cannot be reached, only `error` is present.

## redact_text

Redacts a string and returns the redacted text plus a report of what changed.

| Argument | Required | Description |
|----------|----------|-------------|
| `text` | yes | The text to redact. |
| `policy` | no | Policy name. Falls back to `PHILTER_DEFAULT_POLICY`, then Philter's own default. |
| `context` | no | Name of a context that already exists in Philter, so the same value maps to the same replacement across calls. See [Configuration](configuration.md#context-and-consistent-pseudonymization). |
| `filename` | no | Document name recorded by Philter for traceability. |

Returns `filtered_text`, `document_id`, `context`, and the redaction report described
below. The original matched values are not included.

## redact_file

Reads a UTF-8 text file from disk, redacts its contents, and returns the result. Useful for
logs, CSV exports, tickets, and transcripts.

| Argument | Required | Description |
|----------|----------|-------------|
| `path` | yes | Path to a UTF-8 text file. |
| `policy` | no | Policy name. |
| `context` | no | Name of an existing Philter context, for consistent replacement across calls. |

**The file on disk is not modified.** The redacted content is returned to the caller.

PDF and other binary formats are not supported in this version; a non-UTF-8 file returns an
error. The file's name is passed to Philter as the document filename.

## explain_redactions

For policy debugging. Shows what a policy redacts in a text and why. Philter runs and
records a full redaction, as for `redact_text`; the tool returns the report rather than the
redacted text.

| Argument | Required | Description |
|----------|----------|-------------|
| `text` | yes | The text to analyze. |
| `policy` | no | Policy name. |
| `include_text` | no | Return the matched sensitive values as well. Default false. |

`include_text=true` puts the original PII and PHI into the model's context. Use it only
when debugging a policy locally against data you are willing to expose. See
[Privacy](privacy.md).

## list_policies

No arguments. Returns `{"policies": [...]}`, the policy names available on the connected
Philter instance.

## get_policy

| Argument | Required | Description |
|----------|----------|-------------|
| `name` | yes | Policy name, as returned by `list_policies`. |

Returns the policy's JSON definition. The name is URL-encoded, so it always names one
policy.

## status

No arguments. Returns Philter's health response as Philter sends it. This is the quickest way
to confirm the server can reach Philter.

It calls `GET /api/health`, which Philter 4.0 answers with `{"status": "UP", ...}` and the
version. If Philter answers that with an error, as Philter 3.x does because it has no
`/api/health`, it tries `GET /api/status` and returns `{"status": "healthy: <version>"}`. If
both fail, it returns the `/api/health` error.

Both endpoints are open, so `status` sends no API key and does not check `PHILTER_API_KEY`. If
`status` succeeds but another tool returns `invalid_credentials` or `missing_scope`, check the
key and its scopes.

## The redaction report

`redact_text`, `redact_file`, and `explain_redactions` all return the same report shape:

| Field | Description |
|-------|-------------|
| `redaction_count` | Number of spans redacted. |
| `redactions_by_type` | Count per filter type, for example `{"NER_ENTITY": 1, "SSN": 1}`. |
| `ignored_count` | Spans the policy matched but deliberately ignored. |
| `spans` | One entry per redaction. |

Each span carries `filter_type`, `character_start`, `character_end`, `confidence`,
`replacement`, and `ignored`. It carries `text` only when `include_text=true` was passed to
`explain_redactions`.
