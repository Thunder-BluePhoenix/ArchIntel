<div align="center">

# 📖 ArchIntel — User Guide

**How to actually use ArchIntel to understand a codebase.**

_Index a repo → chat with citations → read its gaps, health, and architecture — in the web app, the browser, or your terminal._

</div>

> Setup lives in the [Operations Manual](28-operations-manual.md). This guide assumes ArchIntel is running.

---

## 1. The mental model (read this first)

Most "chat with your code" tools embed text and do similarity search. ArchIntel adds three things that change what you can ask:

| Capability | What it lets you ask |
|------------|----------------------|
| 🧩 **AST chunking** | "show me the `verify_token` function" — chunks are whole functions/classes, not arbitrary windows. |
| 🕸️ **Call graph** | "what calls this?" / "what would break if I change it?" — answers traverse real call edges. |
| 🕳️ **Gap detection (negative retrieval)** | "what's **missing**?" — untested code, stale docs, drift. _You can't embedding-search for the absence of a thing_ — this is ArchIntel's moat. |

Everything you see is **grounded**: every answer cites `file:line` for the code it used.

---

## 2. Index a repository

Point ArchIntel at a repo (a GitHub URL, or a local path):

- **Web:** paste the URL on the landing page → watch the progress bar → land in the workspace.
- **CLI:** `archintel index https://github.com/pallets/flask`
- **Extension:** open the repo on github.com, click the ArchIntel icon → it auto-indexes.

Indexing parses the code into structure (chunks + graph), embeds it, and computes gaps + a health score. Re-indexing the same repo is fast — only changed code is re-processed.

---

## 3. Chat (grounded answers)

Ask anything about the repo. Answers stream in, and each one carries **citation cards** — click to see the exact code (`file:line`, syntax-highlighted).

**Good questions to start with:**
- *"How does request routing work?"*
- *"Where is authentication handled?"*
- *"Walk me through what happens when a request comes in."*

Notice the **`via`** tag on each citation:
- `vector` — found by semantic/lexical similarity
- `graph` — pulled in by following call edges (a caller/callee of a matched chunk)
- `gap` — surfaced because your question was about what's missing

> **Gap-aware chat:** ask *"what parts of auth aren't tested?"* and ArchIntel injects relevant gaps into the answer, plus the **callers** of the gapped code so you see the blast radius.

---

## 4. The Gaps dashboard 🕳️

The headline feature. Gaps are grouped into three families:

| Family | Detectors | Example |
|--------|-----------|---------|
| **Coverage** | untested · undocumented · orphan (dead code) · no-error-handling | "Public function `charge()` has no test" |
| **Consistency** | docstring drift · doc↔code drift · test↔code drift · contract drift | "Test imports `verify_token` which no longer exists" |
| **Staleness** | stale doc · stale neighborhood · stale test | "This test is ~120d older than the code it exercises" |

Each gap has a **severity** (critical/high/medium/low) and a **score**. Filter by family, severity, or file path. Heuristic detectors are confidence-capped and honestly labeled — they're leads, not verdicts.

- **CLI:** `archintel gaps flask --family coverage --severity high`
- **Badge:** embed the health badge in a README — `GET /repo-health/{id}/badge` returns an SVG.

---

## 5. Repo Health 🩺

A single **0–100 score** rolled up from four sub-scores: **test coverage**, **documentation**, **staleness**, and **dead code**. The Health tab shows the score, sub-score bars, a **sparkline** of how it's trended across re-indexes, and the **biggest draggers** (the specific gaps pulling the score down — click through to them). A per-repo **cost** line shows what indexing + chat have spent.

---

## 6. The Architecture Graph 🕸️

An interactive map of the codebase:

- **Module level** — files as nodes, dependencies as edges (the big picture).
- **Symbol level** — functions/methods, with a **focus** on any symbol to see its N-hop neighborhood.
- **`include_external`** — show calls out to stdlib / third-party libraries as dashed edges.
- **Node inspector** — click a node for its source (highlighted) + the **gaps on that node**.
- **"Explain this graph"** — an LLM narration of the visible architecture.

### 6.1 Ask the graph in plain English

The **"Ask the graph"** bar translates a question into a graph view:

| You type | ArchIntel shows |
|----------|-----------------|
| *"what depends on `dispatch_request`?"* | in-edges (callers) around that hub |
| *"what does `index` call?"* | out-edges (callees) |
| *"the most central modules"* | top nodes by centrality |
| *"an overview of the architecture"* | the module-level map |

An **interpretation chip** shows how your question was read (intent · focus · direction · depth · confidence). If ArchIntel isn't sure which symbol you meant, it offers **alternatives** and a **"run anyway"** button instead of guessing.

---

## 7. PR Review (Chrome extension) 🔍

Open a **pull request** on github.com and the side panel grows a **PR Review** tab. It overlays the PR's diff on the indexed repo and tells you:

- **Diff stats** — files changed, +/− lines.
- **Blast radius** — who calls the changed code (direct + indirect), and which callers lack tests.
- **Gap delta** — gaps this PR **introduces** (e.g. a new untested function) vs **resolves**, as badges.
- **Change-tagged citations** — each cited chunk flagged `added` / `changed` / `deleted`.

Ask follow-ups too: *"is this change risky?"*, *"what tests should I add?"*

---

## 8. Multi-repo groups (microservices) 🔗

Group several repos and query across them:

- Create a group (members must share one embedding model).
- **Chat across the group** — answers fan out to every member and cite **which repo** each snippet came from.
- **Cross-repo edges** — ArchIntel infers links between services (e.g. a shared symbol/contract, or an HTTP call referencing another service).
- **Group graph / gaps** — repos as containers, plus a per-repo gap rollup.

Great for *"how does service A talk to service B?"* across a microservice estate.

---

## 9. Tips & FAQ

**Q: Lexical vs semantic search?** The default embedder is lexical (zero-dependency, offline). For meaning-based retrieval that catches paraphrases, switch to `sentence-transformers` (Operations Manual §3.3) — it re-indexes once.

**Q: My answer says "the context is insufficient."** That's honest grounding — ArchIntel won't invent. Try rephrasing, raising `top_k`, or focusing on a symbol you know exists.

**Q: A gap looks wrong.** Heuristic detectors (orphan, no-error-handling, drift) are confidence-capped on purpose — treat them as leads. Exact detectors (untested) rank above them.

**Q: Can it write code?** No — by design ArchIntel *advises* (including a pre-write "check before write" consistency report for host agents), but never writes. It's read-only understanding.

**Q: Does my code leave my machine?** Only as LLM/embedding API calls. Use Ollama + the local embedder (or `SYNAPSEOS_MODE`) for **zero** external calls.

---

<div align="center">

**See also:** [Operations Manual](28-operations-manual.md) · [Learning Guide](../learning.md) · [Negative Retrieval Deep Dive](09-negative-retrieval-deep-dive.md)

</div>
