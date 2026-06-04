"""Chunkers turn source files into canonical Chunks (docs/06 §6.2).

Phase 0 ships a naive line-window chunker. AST chunkers (Python `ast`, tree-sitter)
replace it in Phase 1 behind the same `Chunker` protocol.
"""
