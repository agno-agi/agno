"""Add the leader and nested member token counts for a single team run."""

from argparse import ArgumentParser
from os import getenv

from agno.agent import Agent
from agno.run.agent import RunOutput
from agno.run.team import TeamRunOutput
from agno.team import Team


def show_usage(run: TeamRunOutput | RunOutput, depth: int = 0) -> int:
    """Print one run and add the usage from any nested member runs."""
    run.raise_for_status()
    name = run.team_name if isinstance(run, TeamRunOutput) else run.agent_name
    indent = "  " * depth
    total = 0
    if run.metrics:
        total = run.metrics.total_tokens
        print(f"{indent}{name}: {total} tokens")
        for role, models in (run.metrics.details or {}).items():
            for model in models:
                print(
                    f"{indent}  {role} {model.id}: {model.input_tokens} in, {model.output_tokens} out"
                )
    else:
        print(f"{indent}{name}: no usage reported")
    if isinstance(run, TeamRunOutput):
        for member in run.member_responses or []:
            total += show_usage(member, depth + 1)
    return total


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--azure", action="store_true", help="Use an Azure Responses deployment."
    )
    args = parser.parse_args()
    model = "openai:gpt-6.1-terra"
    if args.azure:
        deployment = getenv("AZURE_OPENAI_DEPLOYMENT")
        if not deployment:
            parser.error("Set AZURE_OPENAI_DEPLOYMENT to your deployment name.")
        model = f"azure-openai-responses:{deployment}"

    researcher = Agent(
        name="Researcher", model=model, role="Supply a fact about Apollo 11."
    )
    research = Team(
        name="Research",
        id="research",
        model=model,
        members=[researcher],
        instructions="Ask Researcher for the fact.",
        store_member_responses=True,
    )
    writer = Agent(
        name="Writer", model=model, role="Summarize the supplied fact in one sentence."
    )
    team = Team(
        name="Space Desk",
        model=model,
        members=[research, writer],
        instructions="""\
Delegate to the Research team as a whole using its ID research.
Then give its result to Writer and return the summary.
""",
        store_member_responses=True,
    )
    result = team.run("Summarize one fact about Apollo 11.")
    result.raise_for_status()
    print(result.content)
    print("Total reported tokens:", show_usage(result))
