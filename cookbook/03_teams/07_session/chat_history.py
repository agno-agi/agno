"""Compare a one-message history window with the full saved conversation."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.team import Team

if __name__ == "__main__":
    from agno.models.openai import OpenAIResponses

    team = Team(
        # Disable provider-side continuation so only the replayed message is visible.
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        members=[Agent(name="Editor", model="openai:gpt-6.1-terra")],
        instructions="Answer short requests directly. Ask the Editor for longer rewrites.",
        db=InMemoryDb(),
        add_history_to_context=True,
        num_history_messages=1,
    )
    for prompt in (
        "Write a one-sentence museum caption about the rings of Saturn.",
        "Shorten the previous caption to five words.",
    ):
        result = team.run(prompt, session_id="captions")
        result.raise_for_status()
        print(result.content)

    print("\nSaved chat, including the first request:")
    for message in team.get_chat_history(session_id="captions"):
        if message.content:
            print(message.role, message.content)
