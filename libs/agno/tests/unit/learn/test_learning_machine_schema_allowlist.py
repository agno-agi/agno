import pytest

from agno.learn.machine import LearningMachine


def test_learning_machine_from_dict_rejects_arbitrary_schema_module(monkeypatch):
    imported = []
    real_import = __import__

    def spy_import(name, *args, **kwargs):
        imported.append(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr("importlib.import_module", spy_import)
    machine = LearningMachine.from_dict(
        {
            "user_profile": {
                "schema": "subprocess.Popen",
            }
        }
    )
    assert "subprocess" not in imported
    assert machine is not None
