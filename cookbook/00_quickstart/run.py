"""Serve the twelve quickstart examples together on localhost."""

from pathlib import Path

from agent_search_over_knowledge import build_knowledge, build_knowledge_agent
from agent_with_guardrails import agent_with_guardrails
from agent_with_learning import build_learning_agent
from agent_with_memory import build_memory_agent
from agent_with_state_management import build_state_agent
from agent_with_storage import build_storage_agent
from agent_with_structured_output import agent_with_structured_output
from agent_with_tools import agent_with_tools
from agent_with_typed_input_output import agent_with_typed_input_output
from agno.os import AgentOS
from human_in_the_loop import human_in_the_loop_agent
from multi_agent_team import multi_agent_team
from sequential_workflow import sequential_workflow

# Load the bundled overview with agent_search_over_knowledge.py before starting.
knowledge = build_knowledge()
agent_os = AgentOS(
    id="Quick Start AgentOS",
    agents=[
        agent_with_tools,
        agent_with_structured_output,
        agent_with_typed_input_output,
        build_storage_agent(),
        build_memory_agent(),
        build_state_agent(),
        build_knowledge_agent(knowledge),
        build_learning_agent(),
        agent_with_guardrails,
        human_in_the_loop_agent,
    ],
    teams=[multi_agent_team],
    workflows=[sequential_workflow],
    knowledge=[knowledge],
    config=str(Path(__file__).with_name("config.yaml")),
    tracing=True,
)
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1", port=7777)
