# Philter MCP

Philter MCP is a [Model Context Protocol](https://modelcontextprotocol.io) server for
agents that run on locally hosted models. It exposes
[Philter](https://www.philterd.ai/philter/)'s PII and PHI redaction as MCP tools, so an
agent can redact what it sends out (messages, shared documents, calls to cloud tools and
APIs, tickets, and logs) before it leaves your machine. MCP is how local-model apps such as
LM Studio and Goose add tools, so no integration code is needed.

> **Warning:** With a cloud-hosted model, Philter MCP does not keep text from the model
> provider. The model writes each tool call's arguments, so text passed to `redact_text`
> has already reached the provider before Philter sees it. With a local model the whole
> conversation stays on your machine, and redaction protects what the agent sends onward.
> To redact prompts an application sends to a cloud model, use
> [Philter AI Proxy](https://www.philterd.ai/philter-ai-proxy/). See [Privacy](privacy.md).

It is a thin client in front of a running Philter instance. Philter does the detection and
redaction; this server makes it callable as MCP tools. Philter runs within your own
environment, so text sent to a tool goes to your Philter instance and nowhere else.

## What it is for

- A local agent that posts to a chat channel, opens a ticket, writes an email, or calls a
  cloud API can redact the text before it goes out.
- A local agent working through logs, CSV exports, or transcripts can produce redacted
  copies to share.
- Redaction becomes a tool the agent calls, configured once in the client.

## What it does not do

It does not detect PII itself. Every tool call is forwarded to Philter, so you need a
Philter instance the server can reach. See [Installation](installation.md).

Detection is probabilistic and policy-driven. These tools are designed to reduce how much
sensitive data reaches a model, and you should validate their output against your own data
rather than assume everything is caught.

## Compatibility

Wraps the Philter 4.0.0 REST API (`/api/explain`, `/api/policies`, `/api/health`).
Requires Python 3.10 or later.

## Next steps

- [Install and run the server](installation.md)
- [Connect it to an MCP client](clients.md)
- [Read what each tool does](tools.md)
- [Understand what does and does not reach the model](privacy.md)
