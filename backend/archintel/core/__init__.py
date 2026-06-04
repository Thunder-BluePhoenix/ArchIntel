"""ArchIntel core engine — framework-free.

LAYERING RULE (docs/24 §6): nothing under `core/` may import fastapi, archintel.api,
archintel.jobs, or any web framework. Clients depend on core; core depends on nothing
client-specific. This keeps the CLI in-process mode and the SynapseOS adapter thin.
"""
