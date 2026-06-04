# 18. Webhook-Triggered Re-index

> Builds on [Re-index Strategy (doc 12)](12-reindex-strategy.md) and the [Security Model (doc 14)](14-security.md). Touches [API Design §5.2](05-api-design.md#52-post-index-repo). **Phase 9** (alongside [diff-aware chat, doc 16](16-diff-aware-chat.md)).

---

## 18.1 Use case

Keep an indexed repo automatically current: a GitHub `push` triggers ArchIntel to re-index just the diff, with no manual action. This composes with two other features:

- **+ Repo health score ([doc 17](17-repo-health-score.md)):** every push appends a health-score point → a live health-over-time sparkline.
- **+ Chrome extension ([doc 15](15-chrome-extension-offline.md)):** the panel can show an accurate "indexed 2 minutes ago" freshness signal instead of stale data.
- **+ Diff-aware chat ([doc 16](16-diff-aware-chat.md)):** a `pull_request` event can pre-warm the PR-review overlay.

The result: ArchIntel's index, gaps, and health track the repo's default branch in near-real-time without polling.

---

## 18.2 GitHub webhook setup

### 18.2.1 Registration
Two paths:
- **Manual (default, least privilege):** the user adds a webhook in the repo's GitHub settings pointing at `https://<host>/api/v1/webhooks/github`, selects the events (§18.2.2), and pastes a secret. No GitHub `admin:repo_hook` scope needed by ArchIntel ([doc 14 §14.2.2](14-security.md#142-github-token-handling)).
- **Auto-registration (optional):** if the user grants `admin:repo_hook`, ArchIntel registers the webhook via `POST /repos/{owner}/{repo}/hooks` and stores the generated secret encrypted ([doc 14 §14.2.1](14-security.md#142-github-token-handling)).

### 18.2.2 Required events
| Event | Why ArchIntel subscribes |
|---|---|
| **push** | default-branch (and tracked-branch) commits → diff re-index (§18.4) |
| **pull_request** | PR opened/synchronized → pre-warm diff-aware chat overlay ([doc 16](16-diff-aware-chat.md)) |

Other events are ignored if delivered.

### 18.2.3 Secret & signature
The webhook is configured with a **per-repo secret** used by GitHub to sign each payload with **HMAC-SHA256** (header `X-Hub-Signature-256: sha256=<hex>`). ArchIntel stores this secret encrypted (same mechanism as GitHub tokens, [doc 14 §14.2.1](14-security.md#142-github-token-handling)) and validates every delivery against it (§18.3, §18.5).

### 18.2.4 Push payload (relevant fields)
```jsonc
{
  "ref": "refs/heads/main",
  "before": "9f8e7d6...",          // SHA before the push  → diff base
  "after":  "a1b2c3d...",          // SHA after the push   → diff head / new indexed SHA
  "repository": { "full_name": "owner/repo", "default_branch": "main", "private": true },
  "commits": [ { "id": "...", "added": [...], "modified": [...], "removed": [...] } ],
  "head_commit": { "id": "a1b2c3d...", "timestamp": "..." }
}
```

---

## 18.3 Webhook endpoint

### `POST /webhooks/github`
```
1. Read raw body + X-Hub-Signature-256 + X-GitHub-Event headers.
2. Identify the repo from repository.full_name → look up its registered webhook secret.
3. VALIDATE the HMAC-SHA256 signature over the raw body (constant-time compare).  # §18.5
      invalid → 401, log to audit (doc 14 §14.4), STOP.
4. Parse the event:
      X-GitHub-Event == "ping"          → 200 (GitHub's test delivery)
      X-GitHub-Event == "push"          → handle_push()
      X-GitHub-Event == "pull_request"  → handle_pull_request()
      else                               → 200 (ignored)
5. handle_push():
      if ref is NOT a tracked branch (default_branch or configured set) → 200, ignore.
      if repo NOT registered in ArchIntel                              → 200, ignore.  # §18.3.1
      else: enqueue async diff re-index (before→after); respond 200 immediately.
6. Respond 200 within GitHub's timeout; ALL real work is async (§18.4).
```

Key properties:
- **Respond fast, work async.** GitHub expects a 2xx within ~10 s. The endpoint validates + enqueues + returns `200`; the re-index runs in the background job queue ([jobs/queue.py](03-folder-structure.md)). The 200 means "accepted," not "done."
- **Signature first.** Nothing is parsed beyond what's needed to find the secret until the HMAC is validated — an unsigned/forged payload never reaches the re-index logic.

### 18.3.1 Unregistered repos are ignored
If a push arrives for a repo ArchIntel has never indexed (no registry record), the webhook **does nothing** (returns 200, logs at debug). ArchIntel does **not** auto-index unregistered repos from webhooks — that would let anyone who can POST a valid-looking payload conscript ArchIntel into indexing arbitrary repos (cost abuse, [doc 14 §14.6](14-security.md#146-cost-protection)). Auto-indexing is an explicit user action only.

---

## 18.4 Re-index behavior on push

Webhook-triggered re-indexes are **always diff re-indexes** ([doc 12](12-reindex-strategy.md)), never full (unless forced by the rules below):

```
handle_push_async(repo, before, after):
    if after == repo.last_commit_sha:           # already indexed this SHA (duplicate delivery)
        no-op, log.
    elif before == repo.last_commit_sha:         # clean fast-forward from our indexed state
        diff = git_diff(before, after)           # exactly the changed files
        diff_reindex(repo, diff, reason="webhook")
    else:                                         # our base is unknown / branch diverged / first webhook
        diff = git_diff(repo.last_commit_sha, after)   # diff from whatever we last had to new head
        # if last_commit_sha is unknown entirely (never fully indexed) → FULL reindex
        diff_reindex_or_full(repo, diff, reason="webhook")
```

- **Diff computation:** `git diff <last_indexed_sha>..<after>` on the cached clone gives the changed-file set; the diff machinery from [doc 12 §12.3](12-reindex-strategy.md#123-diff-algorithm) categorizes chunks (ADDED/CHANGED/MOVED/RENAMED/DELETED), re-embeds only what changed, partially invalidates the call graph ([§12.4](12-reindex-strategy.md#124-call-graph-partial-invalidation)) and gaps ([§12.5](12-reindex-strategy.md#125-gap-invalidation)).
- **Unknown base (first webhook / divergence):** if `repo.last_commit_sha` is unknown or no longer an ancestor, fall back to a **full re-index** at `after` (correctness over optimization). Once indexed, subsequent pushes fast-forward cleanly.
- **Force-push / branch rewrite:** detected when `before` isn't an ancestor of `after`; treated as unknown-base → diff from last indexed SHA (or full).
- After completion, `last_commit_sha = after`, health re-computed ([doc 17 §17.3](17-repo-health-score.md)), `reindex_reason="webhook"` recorded ([doc 12 §12.7](12-reindex-strategy.md#127-re-index-status-reporting)).

### 18.4.1 Concurrent webhook handling
Pushes can arrive faster than a re-index completes (rapid merges). Per-`repo_id` serialization ([doc 12 §12.6.1](12-reindex-strategy.md#126-re-index-triggers)):

```
if a re-index is in progress for this repo:
    enqueue this one (do NOT drop it)
    coalesce: if multiple webhooks queue up, keep only the LATEST `after` SHA
              (intermediate SHAs are superseded — only the newest matters)
```

So a burst of 5 pushes while one re-index runs results in **one** follow-up re-index to the latest SHA, not five — efficient and always converging to current HEAD. Each accepted webhook is still audited individually ([doc 14 §14.4](14-security.md#144-private-repo-exposure)).

---

## 18.5 Security

| Control | Detail |
|---|---|
| **Signature validation** | HMAC-SHA256 over the **raw** request body with the per-repo secret; **constant-time** compare (`hmac.compare_digest`) to prevent timing attacks. Invalid → `401`, audited. This is the primary defense against forged pushes (T6, [doc 14 §14.1](14-security.md#141-threat-model)). |
| **Per-repo secret, encrypted** | Each repo's webhook secret stored encrypted at rest, same as GitHub tokens ([doc 14 §14.2.1](14-security.md#142-github-token-handling)); never logged. |
| **IP allowlisting (optional)** | GitHub publishes its webhook source IP ranges (via `GET /meta`); a config flag (`WEBHOOK_IP_ALLOWLIST`) restricts deliveries to those ranges. Off by default (signature is sufficient), available for hardened deployments. |
| **Payload size limit** | Bodies above `WEBHOOK_MAX_BYTES` (default 2 MB) are rejected (`413`) before parsing — webhook payloads are small; a huge body is abuse. |
| **No code from the payload** | ArchIntel re-clones at `after` and re-reads from the pinned SHA; it **never trusts code content from the webhook payload** (the payload only supplies SHAs/refs). This prevents payload-injected content from poisoning the index. |
| **Rate limiting** | Per-repo webhook rate limit (coalescing in §18.4.1 already bounds work; an additional hard cap guards against a misconfigured/abusive hook). |

The cross-cutting tracker item **"Security: webhook signatures validated before processing"** ([doc 10](10-phase-tracker.md)) gates this.

---

## 18.6 Status & notifications

### 18.6.1 In-app status
The web app distinguishes webhook-triggered from manual re-index via `reindex_reason` ([doc 12 §12.7](12-reindex-strategy.md#127-re-index-status-reporting)):
- A repo that just auto-re-indexed shows an **"auto-reindexed {relative time} (push to main)"** badge, vs **"reindexed by you"** for manual.
- The re-index diff summary ([doc 12 §12.7.1](12-reindex-strategy.md#127-re-index-status-reporting)) is shown the same way regardless of trigger.
- The Chrome extension's freshness signal ([doc 15](15-chrome-extension-offline.md)) reflects the webhook-updated `last_commit_sha`.

### 18.6.2 Outbound notifications (optional)
A deployment can configure an outbound notification when a push **significantly changes the health score** ([doc 17](17-repo-health-score.md)):
- `NOTIFY_WEBHOOK_URL` (Slack/Discord incoming webhook) receives a message when `|Δ overall health| ≥ HEALTH_NOTIFY_DELTA` (default 5 points) after a push — e.g. *"⚠ `payments-svc` health dropped 82 → 74 after push a1b2c3 (4 untested functions added)."*
- Notifications are **outbound-only**, fire-and-forget, and never block the re-index; disabled by default (opt-in per repo/deployment).
- This closes the loop: a push that introduces gaps ([doc 16 §16.5 gap delta](16-diff-aware-chat.md#165-gap-delta)) can proactively alert the team, not just sit in a dashboard.

---

## 18.7 Phase placement

**Phase 9**, co-developed with [diff-aware chat (doc 16)](16-diff-aware-chat.md) — both consume the `pull_request`/`push` events and the diff/overlay machinery. Dependencies:

| Depends on | For |
|---|---|
| [Re-index Strategy (doc 12)](12-reindex-strategy.md) | the entire diff re-index it triggers |
| [Security Model (doc 14)](14-security.md) | signature validation, secret encryption, IP allowlist |
| [Repo registry (Phase 0)](07-phase-plan.md#phase-0) | the "is this repo registered?" check |
| [Repo health (doc 17)](17-repo-health-score.md) | health-delta notifications (optional) |

Exit criteria (added to the [phase tracker, doc 10](10-phase-tracker.md) Phase 9 section): valid signed push triggers a diff re-index; forged signature is rejected `401` and audited; concurrent pushes coalesce to the latest SHA; unregistered-repo push is ignored.
