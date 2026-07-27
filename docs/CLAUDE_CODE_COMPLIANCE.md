# Claude Code integration boundary

Neyvia invokes the official `claude` executable as a user-owned child process.
It does not extract, copy, translate, or reuse OAuth tokens from Codex, ChatGPT,
or another subscription product.

## Supported authentication

- Official Claude Code login with a Claude subscription or Anthropic Console.
- `ANTHROPIC_API_KEY` supplied to the child process by the operator.
- Amazon Bedrock or Google Vertex AI using Claude Code's documented flags and
  ambient enterprise credentials.
- An operator-owned gateway that implements Anthropic's Messages API and uses
  its own gateway credential. A custom base URL must use the explicit
  `anthropic-gateway` or `enterprise-gateway` profile mode.

OpenAI-compatible proxies, Codex OAuth forwarding, CLIProxyAPI token conversion,
and third-party Claude compatibility routers are rejected by the Neyvia harness
profile boundary.

## Execution constraints

Neyvia uses Claude Code's documented non-interactive JSON transport. A regular
chat turn is read-only, limited to eight turns, and exposes only Read, Glob, and
Grep. A user-authorized mission is limited to 24 turns and exposes Read, Glob,
Grep, Edit, Write, and Bash. Neyvia keeps artifact custody, permissions,
orchestration state, identity, durable memory, and evidence capture outside the
Claude subprocess.

## Operator setup

1. Install the official package: `npm install -g @anthropic-ai/claude-code`.
2. Use `claude auth login`, an Anthropic API key, Bedrock, or Vertex.
3. Verify with `claude auth status` and `claude --version`.
4. Select Claude Code in Neyvia and run a bounded read-only conversation before
   authorizing file-editing missions.

Official references:

- https://docs.anthropic.com/en/docs/claude-code/getting-started
- https://docs.anthropic.com/en/docs/claude-code/cli-usage
- https://docs.anthropic.com/en/docs/claude-code/llm-gateway
