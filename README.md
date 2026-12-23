# philter-mcp

A [Model Context Protocol](https://modelcontextprotocol.io) (MCP) server for agents that
run on **locally hosted models**. It exposes [Philter](https://www.philterd.ai/philter/)'s
PII and PHI redaction as MCP tools, so an agent can redact what it sends out (messages,
shared documents, calls to cloud tools and APIs, tickets, and logs) before it leaves your
machine. MCP is how local-model apps such as LM Studio and Goose add tools, so no
integration code is needed.

> **With a cloud-hosted model, philter-mcp does not keep text from the model provider.**
> The model writes each tool call's arguments, so text passed to `redact_text` has already
> reached the provider before Philter sees it. With a local model the whole conversation
> stays on your machine, and redaction protects what the agent sends onward. To redact
> prompts an application sends to a cloud model, use
> [Philter AI Proxy](https://www.philterd.ai/philter-ai-proxy/) instead.

**Compatible with Philter 4.0.0.** It wraps the Philter 4.0.0 REST API (`/api/explain`,
`/api/policies`, `/api/health`); you point it at a running Philter instance.

📖 **[Read the documentation](https://philterd.github.io/philter-mcp/)** for installation,
client setup, the full tool reference, and configuration.

## Why

- A local agent that posts to a chat channel, opens a ticket, writes an email, or calls a
  cloud API can redact the text before it goes out.
- A local agent working through logs, CSV exports, or transcripts can produce redacted
  copies to share.
- Redaction becomes a tool the agent calls, configured once in the client.

Philter runs within your own environment, and this server is a thin client in front of it.
Text sent to a tool goes to your Philter instance and nowhere else.

## What the model sees

The redaction report contains filter types, character positions, confidence, and the
replacement token, but not the matched text, so a tool result does not add the original
values to the model's context. The text the model passed to `redact_text` is already in
its context, because the model wrote it. `redact_file` is different: the model passes only
a path, so a file's raw contents reach Philter without passing through the model, as long
as the agent does not also read the file itself. `explain_redactions` can opt in to
returning matched values for local policy debugging with `include_text=true`.

Detection is probabilistic and policy-driven. It reduces how much sensitive data reaches a
model rather than eliminating it, so validate output against your own data.

## Tools

| Tool | Description | Read-only |
|------|-------------|-----------|
| `redact_text` | Redact PII/PHI from a string; returns redacted text plus a report. | no |
| `redact_file` | Redact PII/PHI from a UTF-8 text file; returns redacted content plus a report. | no |
| `explain_redactions` | Show what a policy redacts and why (policy debugging). | no |
| `list_policies` | List the policies available on the connected Philter instance. | yes |
| `get_policy` | Return a policy's JSON definition. | yes |
| `status` | Return the connected Philter instance's health. | yes |

Full arguments and return shapes: [Tools](https://philterd.github.io/philter-mcp/tools/).

## Install

Requires a running Philter 4.0.0 instance reachable from where this server runs, and
Python 3.10 or newer if installing from source.

> **Not yet published to PyPI.** Until it is, install from source or use the Docker image:
>
> ```bash
> pip install git+https://github.com/philterd/philter-mcp
> ```

The published image runs the stdio transport by default, so an MCP client can launch it
directly:

```bash
docker run -i --rm \
  --add-host=host.docker.internal:host-gateway \
  -e PHILTER_BASE_URL=https://host.docker.internal:8080 \
  -e PHILTER_API_KEY=sk_... \
  -e PHILTER_VERIFY_SSL=false \
  philterd/philter-mcp
```

`host.docker.internal` is the Docker host, where Philter runs in this example. The
`--add-host` flag makes it resolve on Linux; Docker Desktop provides it already.

See [Installation](https://philterd.github.io/philter-mcp/installation/) and
[Docker](https://philterd.github.io/philter-mcp/docker/), including running it as a
networked service.

## Configure a client

Claude Code, using the image:

```bash
claude mcp add philter \
  --env PHILTER_BASE_URL=https://host.docker.internal:8080 \
  --env PHILTER_API_KEY=sk_... \
  --env PHILTER_VERIFY_SSL=false \
  -- docker run -i --rm --add-host=host.docker.internal:host-gateway \
  -e PHILTER_BASE_URL -e PHILTER_API_KEY -e PHILTER_VERIFY_SSL philterd/philter-mcp
```

Claude Desktop, Cursor, and others are covered in
[MCP Clients](https://philterd.github.io/philter-mcp/clients/). Claude Code and Claude
Desktop use cloud-hosted models, so text passed to `redact_text` from them has already
reached the provider; they are useful for trying the tools and for `redact_file`.

Configuration is entirely through environment variables, chiefly `PHILTER_BASE_URL`,
`PHILTER_API_KEY`, `PHILTER_DEFAULT_POLICY`, `PHILTER_CA_CERT`, and `PHILTER_VERIFY_SSL`. See
[Configuration](https://philterd.github.io/philter-mcp/configuration/).

Philter 4.0 requires an API key. The key needs the `redact` scope for `redact_text`,
`redact_file`, and `explain_redactions`, and `policies:read` for `list_policies` and
`get_policy`. Philter's Docker image serves HTTPS with a self-signed certificate: trust it with
`PHILTER_CA_CERT`, or turn verification off with `PHILTER_VERIFY_SSL=false` as in the
examples above.

## Development

```bash
git clone https://github.com/philterd/philter-mcp
cd philter-mcp
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest
```

The tests use a mocked HTTP transport, so no running Philter instance is required.

Documentation lives in `docs/` and is published to GitHub Pages on every push to `main`.

## Community

Questions, ideas, or want to contribute? Users and developers are welcome to
[join the Philterd Slack workspace](https://philterd.ai/slack/).

## Related

- [Philter](https://www.philterd.ai/philter/): the self-hosted redaction API this wraps.
- [Philter AI Proxy](https://www.philterd.ai/philter-ai-proxy/): redacts the prompts an
  application sends to an LLM provider, cloud-hosted or local, before they leave your
  network. Use it rather than this server to keep data from a cloud model.

## License

Apache License 2.0. See [LICENSE](LICENSE).
