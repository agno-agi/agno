"""Goals declarations, legacy configuration and manager defaults."""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from agno.company import CompanyConfig, Product
from agno.db.sqlite import SqliteDb
from agno.goals import Goal, Goals, Routine, Source
from agno.os import AgentOS
from agno.os.config import AgentOSConfig


@pytest.fixture
def db(tmp_path):
    return SqliteDb(db_file=str(tmp_path / "os.db"))


def test_old_and_new_names_share_the_same_objects(db):
    from agno import company, os

    assert Goals is os.Goals is CompanyConfig is os.CompanyConfig
    assert Goal is Product is company.Goal
    assert Routine is company.Routine and Source is company.Source
    config = CompanyConfig(db, None, [Goal(name="Docs")], cron_expr="0 1 * * *")
    agent_os = AgentOS(company=config, telemetry=False)
    assert agent_os.goals is agent_os.company is config
    assert replace(config, products=[]).goals == []
    assert config.cron == "0 1 * * *" and config.goals[0].name == "Docs"


def test_explicit_goals_without_a_manager(db, tmp_path):
    assert AgentOS(db=db, telemetry=False).goals is None
    assert AgentOS(db=db, goals=[], telemetry=False).goals.goals == []
    assert AgentOS(db=db, goals=False, telemetry=False).goals is None
    separate = SqliteDb(db_file=str(tmp_path / "goals.db"))
    config = Goals(db=separate, goals=[Goal(id="docs", name="Docs")])
    agent_os = AgentOS(db=db, goals=config, telemetry=False)
    assert agent_os.goals is agent_os.company is config
    assert agent_os._company_db is separate
    with TestClient(agent_os.get_app()) as client:
        assert client.get("/company/goals/docs").json()["name"] == "Docs"
        assert separate.get_goal("docs")["name"] == "Docs"
        assert db.get_goal("docs") is None


@pytest.mark.parametrize("key", ["goals:", "company:\n  goals:", "company:\n  products:"])
def test_yaml_declarations_use_python_resources(db, tmp_path, key):
    path = tmp_path / "config.yaml"
    path.write_text(key + "\n    - name: Docs\n      id: docs\n")
    config = Goals(name="Acme")
    agent_os = AgentOS(db=db, config=str(path), goals=config, telemetry=False)
    assert agent_os.goals.name == "Acme" and not config.goals
    assert agent_os.goals.goals == [Goal(id="docs", name="Docs")]
    with TestClient(agent_os.get_app()) as client:
        assert client.get("/company/goals/docs").status_code == 200
        response = client.get("/config").json()
        assert "goals" not in response and response["company"] is not None


def test_reject_conflicting_settings_before_startup(db):
    goal = Goal(name="Docs")
    with pytest.raises(ValueError, match="either goals"):
        AgentOS(db=db, company=CompanyConfig(), goals=[])
    with pytest.raises(ValueError, match="code or config"):
        AgentOS(db=db, goals=[goal], config=AgentOSConfig(goals=[goal]))
    with pytest.raises(ValueError, match="company.goals"):
        AgentOS(db=db, config=AgentOSConfig(goals=[goal], company={"goals": [goal]}))
    for config in (AgentOSConfig(goals=[]), AgentOSConfig(company={})):
        with pytest.raises(ValueError, match="goals=False"):
            AgentOS(db=db, goals=False, config=config)
    with pytest.raises(TypeError, match="AgentOS.goals"):
        AgentOS(db=db, goals=True)
    with pytest.raises(ValueError, match="supported database"):
        AgentOS(goals=[goal])
