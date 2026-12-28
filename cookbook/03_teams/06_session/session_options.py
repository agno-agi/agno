"""Name a cached team conversation and read its saved messages."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.models.openai import OpenAIResponses
from agno.team import Team

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--generate", action="store_true", help="Ask the model to name the session."
    )
    options = parser.parse_args()
    editor = Agent(
        name="Editor",
        id="editor",
        model="openai:gpt-6.1-terra",
        role="Draft short book club notices.",
    )
    team = Team(
        # Replay local history without continuing a stored provider response.
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        members=[editor],
        db=InMemoryDb(),
        session_id="reading-group",
        cache_session=True,
        add_history_to_context=True,
        instructions="Ask Editor to draft the notice. Include any details from earlier requests.",
    )
    for question in (
        "Announce a book club meeting on Tuesday.",
        "Add a 6 pm start time.",
    ):
        result = team.run(question)
        result.raise_for_status()
        print(result.content)

    if options.generate:
        team.set_session_name(autogenerate=True)
    else:
        team.set_session_name(session_name="Tuesday book club")
    print("Name:", team.get_session_name())
    session = team.get_session()
    if session:
        print("Session messages:", len(session.get_messages()))
    for message in team.get_chat_history():
        if message.content:
            print(message.role, message.content)
