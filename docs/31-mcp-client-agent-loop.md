# 31. MCP Client + Provider Adapter + Agent Loop

ArchIntel's chat is not just RAG — it is a **full agentic loop**. An embedded MCP client
decides which tools to call, executes them against ArchIntel's own MCP server *and* any
connected external MCP servers (GitHub, Linear, filesystem, …), feeds results back to the
LLM, and repeats until a final answer is reached.

The LLM that drives the loop is **provider-agnostic**: Groq, Claude, OpenAI, and Ollama
all work through a single `ToolCallingAdapter` interface.

---

## 31.1 Why a built-in MCP client

Without a built-in client, every killer workflow in the brainstorm requires Claude Desktop or
Cursor to be present as the MCP client. That is:

- **Distribution lock-in** — ArchIntel only works for users who have Claude Desktop.
- **No Groq / OpenAI / Ollama** — Claude Desktop uses Claude. Full stop.
- **No CI** — CI pipelines cannot run Claude Desktop.
- **No external MCP consumption** — ArchIntel cannot call GitHub MCP mid-query on its own.

Building the client into ArchIntel removes all four constraints. The web chat UI, the CLI,
and the GitHub Action all become first-class agentic surfaces — each using the user's
preferred LLM provider.

---

## 31.2 Architecture

```
User question (web UI / CLI / GitHub Action)
              │
              ▼
┌─────────────────────────────────────────────────┐
│              AgentLoop                          │
│  messages ──► ToolCallingAdapter ──► LLM        │
│       ▲              │                          │
│       │    tool_calls▼                          │
│  results ◄─ MCPClient.call_tool(name, args)     │
│              │                                  │
│     ┌────────┴──────────────────────┐           │
│     │       MCPRegistry             │           │
│     ├── ArchIntelMCPServer (local)  │           │
│     ├── GitHubMCPServer (optional)  │           │
│     ├── LinearMCPServer  (optional) │           │
│     └── … any MCP server …          │           │
└─────────────────────────────────────────────────┘
              │
              ▼
       Final answer + citations + tool trace
```

### Key components

| Component | File | Responsibility |
|---|---|---|
| `AgentLoop` | `core/agent/loop.py` | Message history, tool-call/result cycle, loop termination |
| `MCPClient` | `core/agent/mcp_client.py` | Speaks MCP protocol, discovers tools, executes calls |
| `MCPRegistry` | `core/agent/registry.py` | Manages connected MCP servers (local + external) |
| `ToolCallingAdapter` | `core/agent/adapters/base.py` | Protocol: `complete_with_tools(messages, tools) → ToolCall | FinalAnswer` |
| `GroqAdapter` | `core/agent/adapters/groq.py` | Groq SDK → OpenAI-style function calling |
| `AnthropicAdapter` | `core/agent/adapters/anthropic.py` | Anthropic SDK → tool_use blocks |
| `OpenAIAdapter` | `core/agent/adapters/openai.py` | OpenAI SDK → function calling (identical shape to Groq) |
| `OllamaAdapter` | `core/agent/adapters/ollama.py` | Local Ollama → OpenAI-compatible function calling |

---

## 31.3 ToolCallingAdapter protocol

```python
from typing import Protocol
from archintel.core.agent.types import Message, MCPTool, ToolCall, FinalAnswer

class ToolCallingAdapter(Protocol):
    name: str  # "groq", "anthropic", "openai", "ollama"

    def complete_with_tools(
        self,
        messages: list[Message],
        tools: list[MCPTool],
        *,
        system: str = "",
        max_tokens: int = 2048,
    ) -> ToolCall | FinalAnswer: ...
```

`MCPTool` maps directly from the MCP tool schema (name + description + inputSchema).
`ToolCall` carries `tool_name` + `args` (dict). `FinalAnswer` carries `text` + optional
`usage` (prompt/completion tokens for cost tracking).

### 31.3.1 Provider matrix

| Provider | Function-calling spec | Adapter translation |
|---|---|---|
| Groq | OpenAI tools array (JSON Schema) | Identity — MCP inputSchema IS JSON Schema |
| OpenAI | Same | Identity |
| Ollama | Same (OpenAI-compatible) | Identity |
| Anthropic | `tools` list with `input_schema`; response has `tool_use` blocks | Rename `inputSchema → input_schema`; unwrap `tool_use` content block |

The Anthropic adapter is the only non-trivial translation — ~40 lines.

---

## 31.4 AgentLoop

```python
class AgentLoop:
    def __init__(
        self,
        adapter: ToolCallingAdapter,
        registry: MCPRegistry,
        *,
        max_rounds: int = 8,
        system_prompt: str = AGENT_SYSTEM_PROMPT,
    ) -> None: ...

    def run(self, question: str) -> AgentResult:
        """Synchronous agentic loop. Returns final answer + full tool trace."""
        ...

    async def stream(self, question: str) -> AsyncIterator[AgentEvent]:
        """Streaming variant — yields tool_call / tool_result / token / done events."""
        ...
```

### Loop flow

```
round 0:  [user: question]
          → adapter.complete_with_tools(messages, tools)
          → ToolCall(tool_name="archintel_list_gaps", args={...})

round 1:  execute tool → result
          append [assistant: tool_call] + [tool: result] to messages
          → adapter.complete_with_tools(messages, tools)
          → ToolCall(tool_name="archintel_chat", args={...})

round 2:  execute tool → result
          → FinalAnswer(text="Based on the gaps found...")

return AgentResult(answer, tool_trace, cost_usd)
```

Termination: `FinalAnswer` received OR `max_rounds` reached (returns best partial answer
with a `truncated=True` flag).

### AgentEvent (for streaming)

```python
@dataclass
class ToolCallEvent:    kind = "tool_call";  tool: str; args: dict
@dataclass
class ToolResultEvent:  kind = "tool_result"; tool: str; result: Any
@dataclass
class TokenEvent:       kind = "token";       delta: str
@dataclass
class DoneEvent:        kind = "done";        answer: str; cost_usd: float; rounds: int
@dataclass
class ErrorEvent:       kind = "error";       message: str
```

The web UI renders tool calls as collapsible "thinking" cards between streaming tokens —
same visual pattern as the existing CommitContext collapsible.

---

## 31.5 MCPClient

```python
class MCPClient:
    """Speaks the MCP protocol to a single MCP server (stdio or HTTP)."""

    async def list_tools(self) -> list[MCPTool]: ...
    async def call_tool(self, name: str, args: dict) -> Any: ...
    async def list_resources(self) -> list[MCPResource]: ...
    async def read_resource(self, uri: str) -> str: ...
```

In sidecar mode the local ArchIntel MCP server is called **in-process** (no stdio/HTTP overhead):
the `MCPClient` wraps direct Python function calls to `mcp/tools/*.py`. External servers
(GitHub, Linear) use stdio transport (subprocess) or HTTP/SSE transport.

---

## 31.6 MCPRegistry

```python
class MCPRegistry:
    """Manages a set of named MCPClients; aggregates their tool lists."""

    def register(self, name: str, client: MCPClient) -> None: ...
    def all_tools(self) -> list[MCPTool]: ...  # union across all servers
    def call_tool(self, tool_name: str, args: dict) -> Any: ...  # dispatches to right client
```

Tool names are globally unique across servers (ArchIntel tools are prefixed `archintel_`;
GitHub tools `github_`; Linear tools `linear_`). The registry routes by prefix.

---

## 31.7 External MCP servers

External servers are optional. The agent loop works with zero external servers — it just has
access to ArchIntel's own tools. When a server is connected, its tools appear automatically
in the tool list that the LLM sees.

### GitHub MCP
Enables during a `chat` or `review_pr` call:
- `github_get_pr(pr_number)` → PR title, description, diff URL
- `github_list_issues(repo)` → open issues, labels
- `github_get_commit(sha)` → full commit message + changed files

**Effect on answers:** "What is this PR about?" now returns the PR description + ArchIntel's
gap delta. The LLM sees both in one context without ArchIntel needing to hard-code GitHub API calls.

### Linear MCP
- `linear_list_issues(team)` → in-progress tickets
- `linear_get_issue(id)` → description, assignee, cycle

**Effect:** gap findings can be cross-referenced with in-progress Linear issues.
"Is anyone already working on fixing the auth coverage gap?" becomes answerable.

### Filesystem MCP (local repos)
- `filesystem_read_file(path)` → live file content (not the indexed snapshot)

**Effect:** "Is this gap still present?" can be answered against the live working tree,
not the last-indexed commit.

### Connecting external servers
Configured in `.env` or ArchIntel Settings → Integrations:

```env
MCP_SERVERS=github,linear
GITHUB_MCP_TOKEN=ghp_...        # reuses the existing integration token
LINEAR_MCP_TOKEN=lin_api_...    # same
```

The MCPRegistry spins up the appropriate subprocesses on startup.

---

## 31.8 Provider selection

### Settings UI
A new "Agent" section in Settings → Providers lets the user:
1. Pick the agent LLM provider (separate from the chat/embedding provider).
2. Enter the API key (reuses IntegrationStore encryption).
3. Select the model (dropdown populated from the provider's model list).

The agent provider defaults to whatever LLM is already configured for chat.

### Per-request override
The `/agent-chat` endpoint accepts `provider` + `model` fields so CI pipelines
can pin to a specific model without changing the server config.

### Environment

```env
AGENT_LLM_PROVIDER=groq              # groq | anthropic | openai | ollama
AGENT_LLM_MODEL=llama-3.3-70b-versatile
AGENT_MAX_ROUNDS=8
```

---

## 31.9 New API surface

### `POST /agent-chat`

```json
{
  "repo_id": "owner__name__model",
  "question": "What are the biggest coverage gaps in the auth module?",
  "provider": "groq",
  "model": "llama-3.3-70b-versatile",
  "stream": true
}
```

Response is an SSE stream of `AgentEvent` objects (tool_call / tool_result / token / done).

The existing `POST /chat` (pure RAG, no tool loop) is preserved. `/agent-chat` is the new
agentic surface. Users can choose which mode they want in the UI.

### `GET /agent/providers`

Returns the list of configured `ToolCallingAdapter` providers with their models and
whether function-calling is supported.

---

## 31.10 Web UI changes

### Chat mode toggle
A segmented control in the chat composer: **RAG** (current) | **Agent** (new).

- RAG mode: existing `POST /chat` path, single retrieval pass, fast.
- Agent mode: `POST /agent-chat`, agentic loop, shows tool-call cards, slower but richer.

### Tool-call cards
Between streaming tokens, the UI renders collapsible cards for each tool call/result:

```
┌─ archintel_list_gaps (coverage, high) ──────── ▾ ─┐
│  → 3 gaps found: untested_function × 2, orphan × 1 │
└───────────────────────────────────────────────────┘
```

Same visual pattern as the CommitContext collapsible already in `MessageList.tsx`.

### Provider badge
The answer card shows which provider/model produced the answer (e.g. `groq · llama-3.3-70b`),
same as the existing `provider_used` field on `ChatResponse`.

---

## 31.11 CLI changes

```bash
archintel agent chat <repo> [--provider groq] [--model llama-3.3-70b-versatile]
```

Streams `AgentEvent`s; renders tool calls as Rich panels, tokens as streaming text.

```bash
archintel agent providers   # list configured adapters
archintel agent tools       # list all tools in the registry (ArchIntel + external)
```

---

## 31.12 Implementation plan

```
backend/archintel/core/agent/
├── types.py           # Message, MCPTool, ToolCall, FinalAnswer, AgentResult, AgentEvent
├── loop.py            # AgentLoop (run + stream)
├── mcp_client.py      # MCPClient (in-process + stdio + HTTP/SSE transport)
├── registry.py        # MCPRegistry
└── adapters/
    ├── base.py        # ToolCallingAdapter Protocol
    ├── groq.py        # GroqAdapter
    ├── anthropic.py   # AnthropicAdapter
    ├── openai.py      # OpenAIAdapter
    └── ollama.py      # OllamaAdapter

backend/archintel/api/
└── routes_agent.py    # POST /agent-chat, GET /agent/providers

web/src/
├── lib/
│   └── agent_sse.ts   # SSE parser for AgentEvent stream
└── components/
    ├── chat/
    │   ├── ToolCallCard.tsx   # collapsible tool-call/result card
    │   └── ChatModeToggle.tsx # RAG | Agent segmented control
    └── settings/
        └── AgentProvidersPanel.tsx
```

---

## 31.13 Done-when (exit criteria)

- `POST /agent-chat` with Groq returns a multi-tool answer for "what are the top 3 coverage gaps?"
  (list_gaps + gap_detail called automatically by the loop).
- Switching to `AnthropicAdapter` produces the same answer structure.
- `OllamaAdapter` works fully offline (zero external network calls).
- External GitHub MCP server connected: answer to "what changed in PR #42?" cites both GitHub
  PR description and ArchIntel gap delta.
- Web UI: Agent mode shows streaming tool-call cards between answer tokens.
- CLI: `archintel agent chat` streams tool panels + tokens in Rich.
- `max_rounds` guard prevents infinite loops; `truncated=True` surfaced to the caller.
- Cost tracked per agent run (each LLM call contributes a `cost_event`).
- Import-linter: `core/agent/` must not import `api/`, `mcp/`, or `fastapi`.

---

## 31.14 Risks

| Risk | Mitigation |
|---|---|
| LLM chooses wrong tools / loops | `max_rounds` hard stop; `system_prompt` steers tool selection |
| Groq/Ollama tool-calling quality vs Claude | Test on real queries during dev; document model recommendations |
| External MCP server subprocess lifecycle | Supervise subprocess; restart on crash; timeout per call |
| Latency (multiple tool rounds) | Show tool-call cards as they arrive; user sees progress not a blank wait |
| Cost blow-up from long loops | `max_rounds` + per-run cost cap (`AGENT_COST_CAP_USD`) |
| Circular tool calls (agent calls chat, chat calls agent) | `MCPRegistry` excludes `archintel_chat` from the agent-mode tool list (use dedicated tools instead) |
