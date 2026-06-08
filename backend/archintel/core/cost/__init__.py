"""Cost tracking (docs/20): meter every LLM + embedding call, attribute spend, cap it.

Framework-free. Pricing resolves from config/pricing.yaml (or a built-in fallback); the
meter records a cost_event per provider call; caps are enforced before incurring cost.
"""
