"""Delegate a market briefing to a web researcher and a report writer."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.team import Team
    from agno.tools.parallel import ParallelTools

    web_researcher = Agent(
        name="Web Researcher",
        role="Find recent, relevant sources on the web using Parallel Search.",
        model="openai:gpt-6.1-terra",
        tools=[ParallelTools(enable_search=True, enable_extract=True)],
    )

    deep_researcher = Agent(
        name="Deep Researcher",
        role="Run deep research with citations using the Parallel Task API.",
        model="openai:gpt-6.1-terra",
        tools=[
            ParallelTools(
                enable_search=False,
                enable_extract=False,
                enable_task=True,
                default_processor="base",
                default_output_schema={"type": "text"},
            )
        ],
    )

    research_team = Team(
        name="Research Team",
        model="openai:gpt-6.1-terra",
        members=[web_researcher, deep_researcher],
        instructions="""\
Coordinate the two researchers to answer the question.
Use the web researcher for breadth and current sources, and the deep researcher for cited, in-depth findings.
Synthesize one clear answer and include the sources.
""",
        show_members_responses=True,
    )

    research_team.print_response(
        "Give me a briefing on the AI web-research API landscape: who the "
        "main players are and what makes each different. Include sources.",
        stream=True,
    )
