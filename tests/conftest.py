import pytest


@pytest.fixture(autouse=True)
def _no_vision_ai_reads(monkeypatch):
    """Tests never send pictures to the real AI; a test that needs the AI reader turns it on itself."""
    import extraction.pe_ai_reader as reader
    monkeypatch.setattr(reader, 'available', lambda: False)
