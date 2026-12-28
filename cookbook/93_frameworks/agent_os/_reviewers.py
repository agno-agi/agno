"""Build reviewers for the same three sample orders in the coding agents chapter."""

from pathlib import Path

SAMPLE_PROJECT = (
    Path(__file__).resolve().parents[2] / "06_coding_agents" / "data" / "sample_project"
)


def agno_reviewer():
    from agno.agent import Agent
    from agno.tools.workspace import Workspace

    return Agent(
        name="Agno Agent",
        model="openai:gpt-6.1-terra",
        tools=[
            Workspace(
                root=SAMPLE_PROJECT, allowed=["read", "list", "search"], confirm=[]
            )
        ],
    )


def claude_reviewer():
    from agno.agents.claude import ClaudeAgent

    return ClaudeAgent(
        name="Claude Code Agent",
        model="claude-sonnet-5-5",
        cwd=str(SAMPLE_PROJECT),
        tools=["Read"],
        allowed_tools=["Read"],
        permission_mode="dontAsk",
        setting_sources=[],
        strict_mcp_config=True,
        max_turns=5,
    )
