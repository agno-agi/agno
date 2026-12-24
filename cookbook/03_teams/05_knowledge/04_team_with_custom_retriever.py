"""Use runtime dependencies to choose the right release checklist for a team."""

from agno.agent import Agent
from agno.run import RunContext
from agno.team import Team

CHECKLISTS = {
    "general": "Run the test suite and ask the release owner to sign off.",
    "mobile": "Test the upgrade on a device and submit the build for store review.",
}


def knowledge_retriever(
    query: str,
    run_context: RunContext,
    **kwargs,
) -> list[dict]:
    """Look up a release checklist for the current project."""
    dependencies = run_context.dependencies or {}
    project = dependencies.get("project_id", "general")
    if project not in CHECKLISTS or "release" not in query.lower():
        return []
    return [{"name": project, "content": CHECKLISTS[project]}]


def main() -> None:
    planner = Agent(
        name="Planner",
        role="Turn the supplied checklist into numbered release steps.",
        model="openai:gpt-6.1-terra",
    )
    team = Team(
        name="Release Team",
        model="openai:gpt-6.1-terra",
        members=[planner],
        knowledge_retriever=knowledge_retriever,
        add_knowledge_to_context=True,
        search_knowledge=True,
        instructions="""\
Use the attached release checklist. Search the knowledge base if you need more detail.
Give the retrieved checklist to the Planner and report which checklist you used.
""",
    )

    question = "Which release steps should I follow?"
    print("General release")
    team.print_response(question, stream=True)
    print("Mobile release")
    team.print_response(question, dependencies={"project_id": "mobile"}, stream=True)


if __name__ == "__main__":
    main()
