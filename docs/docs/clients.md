# MCP Clients

The server is launched by your MCP client over stdio. Configuration is passed as
environment variables. See [Configuration](configuration.md) for the full list.

The examples below use the Docker image, which requires no Python environment. If you
installed from source, replace the command with `philter-mcp` and drop the `args`.

`PHILTER_API_KEY` is a Philter API key with the `redact` scope, plus `policies:read` for
`list_policies` and `get_policy`. The examples turn TLS verification off for Philter's
self-signed certificate; to verify it instead, see [Configuration](configuration.md#tls).

## Claude Desktop

Edit `claude_desktop_config.json` through Settings, Developer, Edit Config:

```json
{
  "mcpServers": {
    "philter": {
      "command": "docker",
      "args": [
        "run", "-i", "--rm",
        "-e", "PHILTER_BASE_URL",
        "-e", "PHILTER_API_KEY",
        "-e", "PHILTER_VERIFY_SSL",
        "philterd/philter-mcp"
      ],
      "env": {
        "PHILTER_BASE_URL": "https://localhost:8080",
        "PHILTER_API_KEY": "sk_...",
        "PHILTER_VERIFY_SSL": "false"
      }
    }
  }
}
```

Restart Claude Desktop. The Philter tools appear in the tools menu.

## Claude Code

```bash
claude mcp add philter \
  --env PHILTER_BASE_URL=https://localhost:8080 \
  --env PHILTER_API_KEY=sk_... \
  --env PHILTER_VERIFY_SSL=false \
  -- docker run -i --rm -e PHILTER_BASE_URL -e PHILTER_API_KEY -e PHILTER_VERIFY_SSL philterd/philter-mcp
```

`claude mcp list` should then show `philter` connected.

## Other clients

Cursor, Continue, Goose, and other MCP clients use the same shape: a command to launch,
optional arguments, and an environment block. Point the command at `docker` or at the
`philter-mcp` console script and set at least `PHILTER_BASE_URL` and `PHILTER_API_KEY`.

For a client that connects to an already-running server rather than launching one, run the
server with `PHILTER_MCP_TRANSPORT=streamable-http` and point the client at
`http://host:8000/mcp`. See [Docker](docker.md).

## Checking the connection

Ask the client to call the `status` tool. It returns the state of the Philter instance the
server is talking to, which confirms both that the client can launch the server and that
the server can reach Philter.

If `status` returns an error, the server started but could not reach Philter. Check
`PHILTER_BASE_URL`, and set `PHILTER_CA_CERT` or `PHILTER_VERIFY_SSL=false` if Philter is
serving its default self-signed certificate. `status` does not use the API key, so if it
works but another tool returns `invalid_credentials` or `missing_scope`, check
`PHILTER_API_KEY` and its scopes.

## Example prompts

Once connected, the tools are invoked by asking for them in plain language:

- "Redact the PII from `./tickets.csv` and show me the result."
- "Before I share this log, redact any personal data: `<paste>`"
- "Which redaction policies are available on my Philter instance?"
- "Using the `hipaa` policy, explain what would be redacted in this note and why."
