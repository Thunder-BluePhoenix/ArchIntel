"""POST /chat — ask a question about an indexed repo (docs/05 §5.3).

Phase 0: vector retrieval → Claude → grounded answer with citations. Streaming (SSE) and
non-streaming are both supported via the `stream` flag.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse, StreamingResponse

from archintel.core.engine import ArchIntelEngine
from archintel.core.models.chat import ChatRequest, ChatResponse, Citation
from archintel.deps import get_engine

router = APIRouter()


def _sse(event: str, data: str) -> str:
    """Format one Server-Sent Event frame."""
    return f"event: {event}\ndata: {data}\n\n"


@router.post("/chat")
async def chat(
    req: ChatRequest, engine: ArchIntelEngine = Depends(get_engine)
):
    """Answer a question. Returns JSON (stream=false) or text/event-stream (stream=true)."""
    if not req.stream:
        response: ChatResponse = engine.chat(req)
        return JSONResponse(status_code=200, content=response.model_dump())

    async def _event_stream() -> AsyncIterator[bytes]:
        try:
            async for event, payload in engine.chat_stream(req):
                if event == "citations":
                    assert isinstance(payload, list)
                    cites = [c.model_dump() for c in payload if isinstance(c, Citation)]
                    yield _sse("citations", json.dumps(cites)).encode()
                elif event == "token":
                    yield _sse("token", json.dumps({"delta": payload})).encode()
                elif event == "error":
                    yield _sse("error", json.dumps(payload)).encode()
                elif event == "done":
                    assert isinstance(payload, ChatResponse)
                    yield _sse("done", json.dumps(payload.model_dump())).encode()
        except Exception as exc:  # noqa: BLE001 - retrieval/setup failure before streaming starts
            yield _sse(
                "error", json.dumps({"message": str(exc), "type": exc.__class__.__name__})
            ).encode()

    return StreamingResponse(_event_stream(), media_type="text/event-stream")
