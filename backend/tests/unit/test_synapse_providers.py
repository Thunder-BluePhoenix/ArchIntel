"""Provider handoff + SynapseOS-mode pinning for the MemoryModule (docs/22 §22.5–22.6)."""

from __future__ import annotations

from archintel.config import Settings
from archintel.core.models.provider import Completion, ProviderCapabilities
from archintel.core.synapseos.adapter import MemoryModule


class HostLLM:
    """A host-supplied provider standing in for SynapseOS's own routing."""

    name = "host-llm"

    def complete(self, messages, **kw):
        return Completion(text="host", model="host-model", provider=self.name)

    async def stream(self, messages, **kw):  # pragma: no cover - unused here
        yield None

    def capabilities(self):
        return ProviderCapabilities(streaming=True, context_window=1000, max_output_tokens=100)


def test_host_provider_overrides_chain(tmp_path):
    s = Settings(sqlite_path=str(tmp_path / "a.db"),
                 chroma_persist_dir=str(tmp_path / "chroma"))
    mem = MemoryModule(llm_provider=HostLLM(), settings=s)
    assert mem._engine.llm.name == "host-llm"  # host policy wins over the default chain


def test_synapseos_mode_pins_local_llm(tmp_path):
    s = Settings(synapseos_mode=True, sqlite_path=str(tmp_path / "b.db"),
                 chroma_persist_dir=str(tmp_path / "chroma2"))
    mem = MemoryModule(settings=s)
    assert mem._engine.llm.name == "ollama"  # local, zero external calls
