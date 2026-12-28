"""Follow a short explanation from researcher to writer in a team trace."""

from os import getenv

if __name__ == "__main__":
    if not getenv("TRACELOOP_API_KEY") or not getenv("OPENAI_API_KEY"):
        raise SystemExit("Set TRACELOOP_API_KEY and OPENAI_API_KEY.")

    from traceloop.sdk import Traceloop

    Traceloop.init(app_name="agno_team")

    from agno.agent import Agent
    from agno.team import Team

    researcher = Agent(
        id="researcher",
        name="Researcher",
        model="openai:gpt-6.1-terra",
        role="Explain how a trace and its spans fit together.",
    )
    writer = Agent(
        id="writer",
        name="Writer",
        model="openai:gpt-6.1-terra",
        role="Turn the research notes into a two-sentence explanation for a beginner.",
    )
    team = Team(
        name="Content Team",
        model="openai:gpt-6.1-terra",
        members=[researcher, writer],
        store_member_responses=True,
        instructions="""\
Ask the Researcher for notes and pass them to the Writer.
Return the Writer's explanation.
""",
    )
    response = team.run("How does OpenTelemetry trace a request to a web service?")
    response.raise_for_status()
    print("Member responses:", len(response.member_responses))
    print(response.content)
