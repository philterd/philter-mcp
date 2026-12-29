# Docker

The image is published on Docker Hub as
[`philterd/philter-mcp`](https://hub.docker.com/r/philterd/philter-mcp), as a
multi-architecture manifest covering `linux/amd64` and `linux/arm64`.

Version tags such as `0.1.0` are immutable. `latest` tracks the most recent release, so
pin a version tag for anything you depend on.

## As a stdio server

The image's default transport is stdio, so an MCP client can launch a container per
session:

```bash
docker run -i --rm \
  -e PHILTER_BASE_URL=https://host:8080 \
  -e PHILTER_API_KEY=sk_... \
  -e PHILTER_VERIFY_SSL=false \
  philterd/philter-mcp
```

To verify Philter's certificate rather than turn verification off, mount it and set
`PHILTER_CA_CERT`:

```bash
docker run -i --rm \
  -e PHILTER_BASE_URL=https://philter.internal:8080 \
  -e PHILTER_API_KEY=sk_... \
  -v "$PWD/philter.pem:/certs/philter.pem:ro" \
  -e PHILTER_CA_CERT=/certs/philter.pem \
  philterd/philter-mcp
```

The certificate must name the host in `PHILTER_BASE_URL`. See
[Configuration](configuration.md#tls).

`-i` is required. Without it the container has no stdin and the server cannot receive MCP
messages. See [MCP Clients](clients.md) for wiring this into an MCP client.

## As a networked service

Set `PHILTER_MCP_TRANSPORT=streamable-http` to run one long-lived server that multiple
clients connect to. The repository includes a compose file:

```bash
docker compose up --build
```

That serves the MCP endpoint at `http://localhost:8000/mcp` and a health endpoint at
`http://localhost:8000/health`.

The compose file points at `host.docker.internal:8080` by default, which reaches a Philter
running on the host. Override it for your environment:

```bash
PHILTER_BASE_URL=https://philter.internal:8080 PHILTER_API_KEY=sk_... docker compose up
```

To run Philter alongside the MCP server, uncomment the `philter` service in
`docker-compose.yaml` and set `PHILTER_BASE_URL=https://philter:8080`. Philter's generated
certificate names `philter`, so `PHILTER_CA_CERT` can verify it there.

## Health endpoint

The networked transports serve `GET /health`:

```json
{"status": "UP", "applicationVersion": "0.2.0"}
```

It is unauthenticated, as health checks are meant to be, and reports only this server's own
state. It deliberately does not probe Philter, so a Philter outage cannot cause an
orchestrator to restart a healthy MCP server. Use the `status` tool to check the backend.

There is no health endpoint under `stdio`, which has no listener.

## Notes

The container runs as an unprivileged user (uid 1000). Port 8000 is exposed but used only
by the networked transports.

To build the image yourself, `build-image.sh` builds both architectures and loads them
locally:

```bash
./build-image.sh 0.2.0
```

Images are published by hand with `push-image.sh`, never by CI. CI builds both
architectures on every push and pull request so a broken Dockerfile fails the build, but no
workflow holds a registry credential.

Before pushing, `push-image.sh` scans both images with [Trivy](https://trivy.dev), which must be installed. It
stops if either has a high or critical vulnerability with a fix available, or if the version is already
published. Set `SKIP_SCAN=1` to push without the scan, or `OVERWRITE=1` to replace a published version.
Record an exception in `.trivyignore`. `latest` and `-SNAPSHOT` tags can always be replaced.
