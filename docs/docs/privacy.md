# Privacy

This server sits between an agent and your data, so what it returns matters as much as what
it redacts.

## Who sees the text

The model writes each tool call's arguments. Text an agent passes to `redact_text` is
therefore already in the model's context, and with a cloud-hosted model it has already
reached the provider before Philter sees it. Philter MCP cannot keep that text from the
model.

With a locally hosted model the whole conversation stays on your machine. Redaction then
protects what the agent sends onward: messages, shared documents, calls to cloud tools and
APIs, tickets, and logs. This is the use Philter MCP is built for.

`redact_file` takes a path, not the text, so a file's raw contents go to Philter without
passing through the model, as long as the agent does not also read the file itself. Only
the redacted contents are returned to the model.

To redact prompts an application sends to a cloud model, use
[Philter AI Proxy](https://www.philterd.ai/philter-ai-proxy/), which redacts each request
before it leaves your network.

## The report leaves out matched values

The redaction tools never return the original sensitive values. The report contains filter
types, character positions, confidence, and the replacement token, but not the matched
text. An agent can see that an SSN was found at characters 43 to 54 and replaced, without
the tool result repeating the SSN.

The one exception is `explain_redactions` with `include_text=true`, which returns the
matched values deliberately. It exists for debugging a policy against your own data
locally. Do not enable it in a client connected to a hosted model.

## Data stays in your infrastructure

Philter runs inside your own environment and this server is a thin client in front of it.
Text sent to a tool goes to your Philter instance and nowhere else. Neither component sends
data to Philterd.

## Files are not modified

`redact_file` reads a file and returns redacted content. It never writes to disk. Anything
that overwrites the original is a decision for the calling application, made explicitly.

## Detection is probabilistic

Philter's detection is policy-driven and probabilistic. It reduces how much sensitive data
passes through; it does not catch everything. Validate output against your own data, and
treat the redaction report as evidence for review rather than proof of completeness.

Use [`explain_redactions`](tools.md#explain_redactions) and
[Philter Scope](https://www.philterd.ai/philter-scope/) to measure a policy against
representative data before relying on it.
