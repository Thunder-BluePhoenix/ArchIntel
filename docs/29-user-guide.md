# 29. User Guide — Using ArchIntel

> For people who want to **understand a codebase** with ArchIntel. No setup here — that's the
> [Operations Manual (doc 28)](28-operations-manual.md). This guide assumes the app is running
> at `http://localhost:3000`.

---

## 29.1 What ArchIntel does for you

You point ArchIntel at a GitHub repository; it reads the whole codebase the way a careful
engineer would — parsing it into functions, classes, and methods, mapping out what calls what,
and noting what's missing — and then lets you **ask questions in plain English** and get
answers **grounded in the actual source**, with citations you can open.

Three things make it more than a search box:

1. **Citations, always.** Every answer links to the exact functions it used. No hand-wavy
   summaries — you can click through to the code.
2. **It follows the call graph.** Ask "how does X work" and it pulls in what X *calls* and what
   *calls X*, even if those aren't word-for-word matches to your question.
3. **It tells you what's missing.** Beyond "what's here," ArchIntel surfaces **gaps** — untested
   public functions, undocumented APIs, docs that drifted from the code, likely dead code.

---

## 29.2 Indexing a repository

1. Open **http://localhost:3000**.
2. Paste a GitHub URL (e.g. `https://github.com/pallets/flask`) and click **Index**.
3. Watch the progress screen. ArchIntel goes through stages:

   | Stage | What's happening |
   |---|---|
   | cloning | fetching the repo at a pinned commit |
   | parsing | discovering source files |
   | chunking | splitting code into functions / classes / methods |
   | graphing | resolving the call graph (who calls whom) |
   | embedding | making the code searchable by meaning |
   | detecting gaps | finding untested / undocumented / stale / dead code |
   | **ready** | you can chat |

4. When it reaches **ready**, the chat opens automatically.

Indexing time scales with repo size — a small/medium repo is typically under a couple of
minutes. You only index a repo once; come back to it anytime via its URL
(`/repo/<repo_id>`).

> **Private repos** need a GitHub token configured by whoever runs the server
> ([doc 28 §28.3.1](28-operations-manual.md#2831-backend-env-env-at-the-repo-root)).

---

## 29.3 Chatting with a repo

Type a question in the composer and press **Send**. The answer **streams in**, then a set of
**citation cards** appears beneath it.

### Good questions to ask

| Goal | Example |
|---|---|
| Understand a feature | "How does request routing work?" |
| Trace a flow | "What happens when a user uploads a file, step by step?" |
| Find where something lives | "Where is authentication handled?" |
| Relational ("what connects") | "What calls `dispatch_request`?" · "What does the config loader depend on?" |
| Quality ("what's missing") | "Which public functions have no tests?" · "What documentation is outdated?" |

### Reading the answer

- **Inline references** like `[chunk:…]` map to the citation cards below.
- **Citation cards** show the symbol, the `file:line` range, and a `via` tag:
  - `vector` — found by semantic search,
  - `graph` — pulled in by following the call graph,
  - `gap` — a quality finding ArchIntel volunteered.
- **Click a card to expand it** and read the actual source, syntax-highlighted.

### When ArchIntel doesn't know

If the retrieved code doesn't actually answer your question, ArchIntel will **say so** rather
than make something up ("The retrieved context does not show how X works"). That's by design —
a grounded "I don't see it" is more useful than a confident guess. If this happens a lot, the
server may be using the basic (lexical) embedder; semantic embeddings give much better recall
([doc 28 §28.7](28-operations-manual.md#287-choosing-providers)).

### Tips

- Be specific. "How does the retry logic in the HTTP client work?" beats "explain the code."
- Follow up. The chat keeps context across turns, so you can drill in.
- Mix intents. "How does auth work, and is any of it untested?" gets both the explanation and
  the relevant gaps.

---

## 29.4 The Gaps dashboard

Click the **Gaps** tab in a repo workspace. This is ArchIntel's distinctive view: not what the
code *is*, but what it's **missing or wrong about**.

### Gap families

| Family | Means | Examples |
|---|---|---|
| **coverage** | something exists but lacks what it should have | untested public function, undocumented API, likely dead code, I/O without error handling |
| **consistency** | two sources disagree | a docstring documents a parameter the function no longer has; docs reference a renamed symbol |
| **staleness** | out of date relative to its surroundings | a doc much older than the code it describes; code untouched while everything around it changed |

### Severity

Each gap is scored and bucketed **info → low → medium → high → critical**. Severity blends how
serious the gap *type* is, how **depended-upon** the affected code is (a missing test on a
function called by 20 others matters more), and the detector's confidence. **Sort by severity
to triage** — fix the high-impact ones first.

### Using it

- **Filter** by family and minimum severity.
- **Click a gap** to expand its detail and a suggested fix.
- A gap on a heavily-used function (high score) is the best place to start.
- If you see a **"may be outdated" banner**, the gaps were computed a while ago and the repo
  may have moved on — re-index to refresh.

### A note on accuracy

Some detectors are exact (a function either has a test edge or it doesn't); others are
heuristic (dead-code and error-handling detection can occasionally misfire — e.g. flagging
code reached only by dynamic dispatch). ArchIntel weights heuristic findings lower and labels
them, but treat them as **leads to verify**, not verdicts.

---

## 29.5 Without the web app (API)

Everything the UI does is available over HTTP if you prefer scripts — see
[doc 28 §28.6](28-operations-manual.md#286-full-start-sequence-copy-paste) for ready-to-run
`curl` commands (`/index-repo`, `/repo-status`, `/chat`, `/repo-gaps`, `/chunks`). A dedicated
CLI (`archintel …`) and a Chrome extension are planned ([Phase 6 / Phase 5](07-phase-plan.md)).

---

## 29.6 FAQ

**Do I have to re-index when the repo changes?**
Yes for now — re-index to pick up new commits (it diffs and only re-embeds what changed, so
it's fast). Automatic webhook re-indexing is a later phase.

**Why did an answer say it couldn't find something that's clearly there?**
Retrieval quality depends on the embedder. The default (lexical) embedder matches on words; the
semantic embedder matches on meaning. Ask whoever runs the server to enable
`sentence-transformers` ([doc 28 §28.7](28-operations-manual.md#287-choosing-providers)).

**Are my private repos safe?**
The repo is indexed locally into the server's own storage; nothing about the code is shared
beyond the LLM call needed to answer your question (and you choose the provider). The full
security model is [doc 14](14-security.md).

**What languages are supported?**
Python and JavaScript/TypeScript (incl. JSX/TSX) get full AST-aware chunking; Markdown is
indexed as docs; other text files fall back to simple chunking.

**Can it tell me what would break if I change a function?**
Partly today (it knows the callers via the call graph). A dedicated PR-review / blast-radius
mode is planned ([doc 16](16-diff-aware-chat.md)).
