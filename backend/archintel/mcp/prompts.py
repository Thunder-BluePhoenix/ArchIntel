"""MCP prompt templates — reusable agentic workflows (doc 30 §30.5)."""

from __future__ import annotations


def register(mcp):  # noqa: ANN001
    @mcp.prompt()
    def onboard_dev(repo_id: str, focus_area: str = "") -> str:
        """New-developer onboarding: architecture tour → top gaps → ownership.

        Produces a multi-step workflow that walks a new developer through the
        repository structure, its highest-priority gaps, and who owns what.
        """
        focus_clause = f" Focus particularly on the '{focus_area}' area." if focus_area else ""
        return f"""You are onboarding a new developer to a codebase.{focus_clause}

Work through these steps in order:

1. Call archintel_repo_status(repo_id="{repo_id}") to confirm the repo is indexed.

2. Call archintel_repo_graph(repo_id="{repo_id}", level="module") to get the architecture.
   Summarise the module structure in plain English — what are the main layers?

3. Call archintel_list_gaps(repo_id="{repo_id}", severity="high", limit=10).
   Explain the top 5 gaps to the new developer: what's missing and why it matters.

4. Call archintel_repo_history(repo_id="{repo_id}", limit=20).
   Identify the most active contributors from recent commits.

5. Call archintel_chat(repo_id="{repo_id}", \
question="What are the main entry points and how does data flow through the system?")

Present the findings as a structured onboarding document: Architecture → Known gaps → \
Who to ask → Where to start."""

    @mcp.prompt()
    def review_codebase(repo_id: str, family: str = "") -> str:
        """Systematic gap sweep: list all gaps, group by module, produce a severity report.

        Produces a prioritised technical-debt report suitable for a sprint planning session.
        """
        family_clause = f' Filter by family="{family}".' if family else ""
        return f"""Perform a systematic gap review of the repository.{family_clause}

Steps:
1. Call archintel_list_gaps(repo_id="{repo_id}", limit=100) to get all gaps.
2. Call archintel_health_score(repo_id="{repo_id}") to get the overall health score.
3. Group the gaps by file/module and by severity (critical → high → medium → low).
4. For each critical or high gap, call archintel_gap_detail to get the full evidence.
5. Produce a report with:
   - Health score summary and trend
   - Top 3 modules with the most gaps
   - Prioritised action list (what to fix first and why)
   - Estimated effort category (quick-win / medium / large) for each top gap"""

    @mcp.prompt()
    def debug_with_history(repo_id: str, symptom: str) -> str:
        """Bug investigation: symptom → relevant code → commit history → gap context.

        Combines semantic search, call-graph expansion, and commit history to help
        diagnose a bug without prior knowledge of the codebase.
        """
        return f"""Investigate this bug symptom in the repository: "{symptom}"

Steps:
1. Call archintel_chat(repo_id="{repo_id}", \
question="Which code is responsible for: {symptom}") to find the relevant chunks.

2. From the citations in step 1, take the top 2 file paths and call:
   archintel_repo_history(repo_id="{repo_id}", file=<path>) for each.
   Look for recent changes that may have introduced the issue.

3. Call archintel_repo_graph(repo_id="{repo_id}", level="symbol", \
focus=<top_symbol_from_step_1>, depth=2)
   to see what calls into and out of the implicated code.

4. Call archintel_list_gaps(repo_id="{repo_id}", limit=50) and filter for gaps
   on the files identified in step 1. Are there known coverage or consistency gaps?

Present a diagnosis: most likely cause, relevant recent commits, and whether any known \
gaps contributed to the bug."""

    @mcp.prompt()
    def find_owners(repo_id: str, path: str) -> str:
        """Find who owns and understands a given file or module.

        Uses commit history and bus-factor gap detection to identify the best people
        to ask about a specific part of the codebase.
        """
        return f"""Find the owners and subject-matter experts for: "{path}"

Steps:
1. Call archintel_repo_history(repo_id="{repo_id}", file="{path}", limit=30).
   Rank contributors by commit frequency and recency.

2. Call archintel_list_gaps(repo_id="{repo_id}") and look for any
   'staleness.bus_factor_risk' gaps on "{path}" — these flag single-author modules.

3. Call archintel_chat(repo_id="{repo_id}", \
question="What does {path} do and who are the main contributors?")

Report:
- Primary owner (most recent + most frequent committer)
- Secondary contacts
- Bus-factor risk (is this a single-author module?)
- What the module does in one paragraph"""
