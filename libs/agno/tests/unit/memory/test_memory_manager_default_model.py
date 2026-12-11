import builtins

import pytest

from agno.memory.manager import MemoryManager


def test_get_model_raises_import_error_when_openai_missing(monkeypatch):
    real_import = builtins.__import__

    def blocked(name, *args, **kwargs):
        if name.startswith("agno.models.openai"):
            raise ModuleNotFoundError("No module named 'agno.models.openai'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocked)
    with pytest.raises(ImportError, match="install `openai`"):
        MemoryManager().get_model()
