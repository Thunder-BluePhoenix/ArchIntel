# 1. Project Overview

## 1.1 What ArchIntel does

ArchIntel turns any GitHub repository into a queryable, structurally-aware knowledge base and lets a human (or another agent) **chat with it**. You give it a repo URL; it clones, parses, chunks, embeds, and indexes the code. Then you ask questions like:

- *"Where is authentication handled and what calls into it?"*
- *"What happens when a user uploads a file — trace the flow."*
- *"Which public functions have no tests?"*
- *"Is the README's description of the config system still accurate?"*
- *"Draw me the module dependency graph."*

The system answers using retrieval over a vector store, **augmented with three structural capabilities** that ordinary RAG-over-code tools lack:

1. **AST-aware chunking** — chunks are whole functions, classes, and methods (with their docstrings, decorators, and imports preserved), not arbitrary 500-token windows that slice a function in half.
2. **Call-graph traversal** — each chunk knows what it *calls out to* and what *calls into it*. Retrieval can expand along these edges, so an answer about a function can pull in its callers and callees even if they weren't lexically similar to the query.
3. **Negative retrieval (gap detection)** — ArchIntel doesn't only find what *is* there; it reasons about what *should* be there and isn't. It surfaces **coverage gaps** (untested/undocumented code), **consistency gaps** (docs/code disagree), and **staleness gaps** (code that hasn't changed while everything around it has, or docs that predate the code they describe).

On top of this it generates **architecture visualizations** — module dependency graphs, call graphs, and layered system diagrams — directly from the indexed structure.

## 1.2 The problem it solves

Onboarding to an unfamiliar codebase is slow and the existing tools fail in predictable ways:

- **Grep / IDE search** finds strings, not concepts, and can't answer "why" or "how does this flow."
- **Generic RAG-over-code** (LangChain + a naive splitter + a vector DB) chops code at arbitrary character boundaries, losing function and class boundaries, and retrieves by surface similarity only — it has no notion of call relationships, and it can never tell you about something that is *absent*.
- **LLM-only "paste the file" workflows** don't scale past a few files and hallucinate about the parts they never saw.

The hardest and most valuable questions about a codebase are **negative and relational**: *"what's missing,"* *"what's inconsistent,"* *"what depends on this,"* *"what would break if I changed this."* These require structure, not just embeddings. ArchIntel is built around exactly those.

## 1.3 How ArchIntel differs from Greptile and Cursor

| Dimension | **ArchIntel** | **Greptile** | **Cursor** |
|---|---|---|---|
| Primary unit of retrieval | AST nodes (function/class/method) with structural metadata | Code + a proprietary code graph | File/edit context in an IDE |
| Negative retrieval / gap detection | **First-class feature** (coverage, consistency, staleness) | No | No |
| Architecture visualization | **Built-in** (module graph, call graph, layered diagram) | Limited | No |
| Call-graph as retrieval expansion | **Yes** — answers traverse `calls_out`/`called_by` edges | Internal graph, not user-exposed as traversal | No (relies on editor context + agents) |
| Deployment model | Self-hostable; ChromaDB; local LLM via Ollama | SaaS | Desktop IDE (proprietary) |
| LLM | Multi-provider, swappable (Claude→Gemini→Ollama) | Managed | Managed (multi-model) |
| Surfaces | Web + Chrome extension + CLI | Web/API/Slack | IDE |
| Embeddability | **Designed as a memory module** for SynapseOS | No | No |
| Openness | Provider-abstracted, BYO-key, offline-capable | Closed SaaS | Closed |

**The one-sentence differentiator:** Greptile and Cursor help you *write and search* code; **ArchIntel helps you *understand the shape and the holes* of a codebase** — what connects to what, and what's missing, inconsistent, or stale — and exposes that as memory other systems can consume.

### Why "negative retrieval" is the moat

Most code-AI tools optimize recall of *present* information. ArchIntel's gap detector inverts the question: given the structure of the repo, it enumerates *expectations* (every public function should have a test; every exported symbol should appear in docs; a docstring describing parameters should match the actual signature) and reports the **violations**. This is something embeddings alone fundamentally cannot do, because you can't embed-search for the absence of a thing.

## 1.4 SynapseOS integration angle

SynapseOS is the larger personal-OS / agent platform this work feeds into. ArchIntel is being built to drop in as a **codebase memory module**:

- **Memory provider contract.** ArchIntel exposes an interface (`index(repo) → repo_id`, `recall(repo_id, query) → structured chunks + gaps + graph slice`) that SynapseOS can call like any other memory source. The indexed repo becomes a persistent, queryable memory of "what this codebase is."
- **Structured recall, not just text.** Because chunks carry call edges and gap annotations, SynapseOS agents can ask relational questions ("what depends on X") and receive graph-shaped answers, not just blobs of text — exactly the kind of memory an autonomous coding agent needs.
- **Shared provider abstraction.** ArchIntel's multi-provider LLM layer (Claude→Gemini→Ollama) is designed to be compatible with / replaceable by SynapseOS's own provider routing, so the module inherits the host's model policy and keys.
- **Offline / local-first.** Because ArchIntel can run entirely on ChromaDB + Ollama, the memory module works in a self-hosted SynapseOS deployment with no external API dependency.

Concretely, Phase 8 ([Phase Plan](07-phase-plan.md#phase-8)) defines the `MemoryModule` adapter that wraps ArchIntel's index/retrieve/gap/graph capabilities behind whatever interface SynapseOS standardizes on. The rest of ArchIntel is built so that this adapter is thin — the web app, extension, and CLI are all just *clients* of the same core that SynapseOS will consume.

## 1.5 Non-goals (for now)

- Not an IDE / not an autocomplete engine (that's Cursor's lane).
- Not a code-editing agent — ArchIntel reads and reasons; it does not open PRs (a later capability, out of scope for these phases).
- Not a general document RAG system — it is specialized for source code and its surrounding artifacts (READMEs, docs, tests, configs).
