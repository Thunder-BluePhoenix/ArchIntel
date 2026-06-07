"""Negative retrieval — gap detection (docs/02 §2.3, docs/06 §6.5, docs/09).

Detectors enumerate expectations over the indexed structure (every exported function should
have a test, docstrings should match signatures, docs/code shouldn't go stale) and emit the
violations as ranked Gaps. Pluggable: each detector implements `GapDetector.detect(ctx)`.
"""
