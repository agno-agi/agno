"""Serve the research agents, team and workflow together on localhost."""

from agent import agent
from agent_with_knowledge import build_knowledge, build_knowledge_agent
from agent_with_learning import build_learning_agent
from agent_with_memory import build_memory_agent
from agent_with_tools import agent_with_tools
from agno.os import AgentOS
from team import multi_agent_team
from workflow import sequential_workflow

# Run agent_with_knowledge.py once to index the quarterly update.
knowledge = build_knowledge()
agent_os = AgentOS(
    id="Research Desk",
    agents=[
        agent,
        agent_with_tools,
        build_knowledge_agent(knowledge),
        build_memory_agent(),
        build_learning_agent(),
    ],
    teams=[multi_agent_team],
    workflows=[sequential_workflow],
    knowledge=[knowledge],
    tracing=True,
)
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1", port=7777)
