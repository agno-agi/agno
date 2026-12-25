"""
Synchronize Shared State over AG-UI
===================================

Give an AG-UI agent a recipe-shaped session state and let its
update_session_state tool emit state snapshots and JSON Patch deltas.

Prerequisites: OPENAI_API_KEY
Run: .venvs/demo/bin/python cookbook/05_agent_os/16_agui/shared_state.py
Try: POST state and ask for a tomato soup at http://localhost:7777/shared-state/agui
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.os.interfaces.agui import AGUI

    db = SqliteDb(
        id="agui-shared-state-db",
        db_file="tmp/agui_shared_state.db",
    )

    initial_recipe = {
        "recipe": {
            "title": "Untitled recipe",
            "skill_level": "Beginner",
            "cooking_time": "30 min",
            "special_preferences": [],
            "ingredients": [],
            "instructions": [],
        }
    }

    recipe_agent = Agent(
        id="agui-recipe-agent",
        name="AG-UI Recipe Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        session_state=initial_recipe,
        add_session_state_to_context=True,
        enable_agentic_state=True,
        instructions="""\
Help the user build one recipe in shared session state.
For each change, call update_session_state with the complete recipe
under the recipe key. Use plain ingredient names without icons or emoji.
Summarize the change in one sentence.
""",
    )

    agent_os = AgentOS(
        id="agui-shared-state-os",
        description="AgentOS emitting AG-UI state snapshots and deltas.",
        agents=[recipe_agent],
        interfaces=[AGUI(agent=recipe_agent, prefix="/shared-state")],
    )

    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
