"""HTTP layer (FastAPI). Thin — validates input and delegates to core.engine.

This package may import core; core must never import this (layering rule, docs/24 §6).
"""
