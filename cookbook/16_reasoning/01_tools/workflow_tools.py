"""Run a research and writing workflow as an agent tool."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.team import Team
from agno.tools.hackernews import HackerNewsTools
from agno.tools.websearch import WebSearchTools
from agno.tools.workflow import WorkflowTools
from agno.workflow.types import StepInput, StepOutput
from agno.workflow.workflow import Workflow


def prepare_research(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Find two sources for a post titled {step_input.input}.")


def prepare_draft(step_input: StepInput) -> StepOutput:
    style = (step_input.additional_data or {}).get("style", "plain English")
    return StepOutput(
        content=f"Title: {step_input.input}\nStyle: {style}\n"
        f"Research notes: {step_input.previous_step_content}"
    )


if __name__ == "__main__":
    web = Agent(
        name="Web researcher",
        model="openai:gpt-6.1-terra",
        tools=[WebSearchTools()],
        role="Find a primary source and include the link.",
    )
    news = Agent(
        name="Hacker News researcher",
        model="openai:gpt-6.1-terra",
        tools=[HackerNewsTools(enable_get_user_details=False)],
        role="Link a relevant top Hacker News story or say if none fits.",
    )
    researchers = Team(
        model="openai:gpt-6.1-terra",
        members=[web, news],
        instructions="""\
Ask both researchers for sources and summarize their findings.
""",
    )
    writer = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Write a short blog post. Cite the sources in the research notes.
""",
    )
    workflow = Workflow(
        name="Blog post",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        steps=[prepare_research, researchers, prepare_draft, writer],
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[
            WorkflowTools(workflow=workflow, enable_think=True, enable_analyze=True)
        ],
        instructions="""\
Run the workflow with the title as input_data and a style in additional_data.
Check the draft for missing sources and identify any gaps after the post.
""",
    )
    agent.print_response(
        "Write a beginner-friendly post titled 'When should I use an agent workflow?'",
        stream=True,
    )
