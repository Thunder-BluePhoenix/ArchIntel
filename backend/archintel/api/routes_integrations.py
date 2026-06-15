"""External integration token management (GitHub, Linear, etc.).

GET  /settings/integrations          → list which integrations are configured
PUT  /settings/integrations/{name}   → set/rotate a token (encrypted at rest)
DELETE /settings/integrations/{name} → remove a token
"""

from __future__ import annotations

import os

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from archintel.core.crypto import decrypt, encrypt
from archintel.core.engine import ArchIntelEngine
from archintel.deps import get_engine

router = APIRouter()

_SUPPORTED = {"github", "linear"}
_KEY_ENV = "ARCHINTEL_MASTER_KEY"


def _master_key() -> bytes | None:
    raw = os.environ.get(_KEY_ENV, "")
    return raw.encode() if raw else None


class IntegrationsStatus(BaseModel):
    configured: list[str]
    supported: list[str]


class IntegrationStatus(BaseModel):
    name: str
    configured: bool


class SetTokenRequest(BaseModel):
    token: str


@router.get("/settings/integrations", response_model=IntegrationsStatus)
def list_integrations(engine: ArchIntelEngine = Depends(get_engine)) -> IntegrationsStatus:
    return IntegrationsStatus(
        configured=engine.integrations.configured(),
        supported=sorted(_SUPPORTED),
    )


@router.get("/settings/integrations/{name}", response_model=IntegrationStatus)
def get_integration(name: str, engine: ArchIntelEngine = Depends(get_engine)) -> IntegrationStatus:
    if name not in _SUPPORTED:
        raise HTTPException(status_code=404, detail=f"Unknown integration: {name}")
    return IntegrationStatus(name=name, configured=name in engine.integrations.configured())


@router.put("/settings/integrations/{name}", response_model=IntegrationStatus)
def set_integration(
    name: str,
    body: SetTokenRequest,
    engine: ArchIntelEngine = Depends(get_engine),
) -> IntegrationStatus:
    if name not in _SUPPORTED:
        raise HTTPException(status_code=404, detail=f"Unknown integration: {name}")
    if not body.token.strip():
        raise HTTPException(status_code=422, detail="Token must not be empty.")
    key = _master_key()
    if key is None:
        raise HTTPException(
            status_code=503,
            detail=f"{_KEY_ENV} is not set — cannot store tokens encrypted. "
                   "Set this env var to a non-empty string to enable integration storage.",
        )
    enc = encrypt(body.token.strip(), key)
    engine.integrations.set(name, enc)
    return IntegrationStatus(name=name, configured=True)


@router.delete("/settings/integrations/{name}", response_model=IntegrationStatus)
def delete_integration(
    name: str,
    engine: ArchIntelEngine = Depends(get_engine),
) -> IntegrationStatus:
    if name not in _SUPPORTED:
        raise HTTPException(status_code=404, detail=f"Unknown integration: {name}")
    engine.integrations.delete(name)
    return IntegrationStatus(name=name, configured=False)


def get_token(name: str, engine: ArchIntelEngine) -> str | None:
    """Helper for other routes to retrieve a decrypted integration token."""
    enc = engine.integrations.get_enc(name)
    if enc is None:
        return None
    key = _master_key()
    if key is None:
        return None
    try:
        return decrypt(enc, key)
    except Exception:
        return None
