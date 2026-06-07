"""Call-graph construction + storage (docs/02 §2.4, docs/06 §6.4).

Phase 3 slice 1: turn each chunk's `raw_call_sites` into resolved intra-repo edges, fill
`calls_out`/`called_by`/`has_test`/degrees/centrality, and persist nodes+edges to SQLite.
Query-time expansion (retrieval/expander.py) and gap detection build on this. Framework-free.
"""
