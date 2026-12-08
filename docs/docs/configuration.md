# Configuration

All configuration is through environment variables. There is no config file.

## Philter connection

| Variable | Default | Description |
|----------|---------|-------------|
| `PHILTER_BASE_URL` | `https://localhost:8080` | Base URL of your Philter instance. |
| `PHILTER_API_KEY` | unset | Philter API key, sent as `Authorization: Bearer <key>`. |
| `PHILTER_DEFAULT_POLICY` | unset | Policy used when a tool call omits `policy`. |
| `PHILTER_CA_CERT` | unset | Path to a PEM certificate or CA bundle to trust for Philter's TLS certificate. |
| `PHILTER_VERIFY_SSL` | `true` | TLS certificate verification. |

## API key and scopes

Philter 4.0 requires an API key on its API; only a few endpoints, such as `/api/health`, are open. Set
`PHILTER_API_KEY` to the key. The server adds the `Bearer ` scheme; a key that already
starts with `Bearer ` is sent unchanged.

Give the key only the scopes the tools you use need:

| Scope | Tools |
|-------|-------|
| `redact` | `redact_text`, `redact_file`, `explain_redactions` |
| `policies:read` | `list_policies`, `get_policy` |

A key without a scope a tool needs makes that tool return `"reason": "missing_scope"`. A
key with only `redact` is enough for redaction; add `policies:read` to let the model browse
policies.

## TLS

Philter's Docker image and cloud marketplace images serve HTTPS with a self-signed
certificate, so by default the server cannot verify it. There are two ways to connect.

**Trust the certificate (preferred).** Save Philter's certificate and point
`PHILTER_CA_CERT` at it:

```bash
openssl s_client -connect localhost:8080 </dev/null | openssl x509 > philter.pem
PHILTER_CA_CERT=$PWD/philter.pem philter-mcp
```

Check that the saved certificate is the one your Philter instance serves. The connection is
then verified, including that the certificate names the host in `PHILTER_BASE_URL`. The
certificate Philter generates names `localhost`, `philter`, `127.0.0.1`, and the value of
Philter's `SSL_CERTIFICATE_HOSTNAME`, so reach Philter by one of those names or set
`SSL_CERTIFICATE_HOSTNAME` when starting Philter. `PHILTER_CA_CERT` also accepts a private
CA bundle, for a Philter certificate issued by your own CA.

**Turn verification off.** `PHILTER_VERIFY_SSL=false` skips verification. The connection
is encrypted but Philter's identity is not checked, so keep this to networks you control.
It overrides `PHILTER_CA_CERT`.

`PHILTER_VERIFY_SSL` treats `false`, `0`, `no`, and `off` as false. Anything else, including
an empty value, is true.

## Server transport

| Variable | Default | Description |
|----------|---------|-------------|
| `PHILTER_MCP_TRANSPORT` | `stdio` | `stdio`, `streamable-http`, or `sse`. |
| `PHILTER_MCP_HOST` | `127.0.0.1` | Bind address. Networked transports only. |
| `PHILTER_MCP_PORT` | `8000` | Bind port. Networked transports only. |

An unrecognized transport value falls back to `stdio` rather than failing. Host and port are
ignored under `stdio`, which has no listener. In a container set
`PHILTER_MCP_HOST=0.0.0.0` so the server is reachable from outside it.

## Policy resolution

A tool call's `policy` argument wins. If omitted, `PHILTER_DEFAULT_POLICY` is used. If that
is unset too, Philter applies its own default policy.

Setting `PHILTER_DEFAULT_POLICY` is worth doing when a client should always use one policy,
because it removes the chance of the model choosing or omitting a policy name.

## Context and consistent pseudonymization

The `context` argument is accepted by `redact_text` and `redact_file`. It groups documents
that belong together. Philter uses it to keep
replacements consistent, so the same source value maps to the same replacement everywhere
within that context. That preserves referential integrity across a set of documents, which
matters when relationships in the data need to survive redaction.

The context must already exist in Philter. Create it with `POST /api/contexts` (a key with
the `contexts:write` scope) before passing its name; Philter refuses a context that does not
exist, and the tool returns `Context does not exist.` A context can also turn on Philter's
redaction ledger, which records each redaction made in it.

Pass the same `context` across related calls. Pass different values when documents should
not share replacements. Omit it to redact without a context.
