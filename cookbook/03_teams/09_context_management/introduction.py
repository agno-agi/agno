"""Inspect a team's opening message across two turns of a new session."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.team import Team

if __name__ == "__main__":
    from agno.models.openai import OpenAIResponses

    team = Team(
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        members=[
            Agent(
                name="Editor",
                model="openai:gpt-6.1-terra",
                role="Suggest names for a fictional climbing club.",
            )
        ],
        introduction="Welcome to the climbing club. Let's name our newsletter.",
        db=InMemoryDb(),
        add_history_to_context=True,
    )

    session_id = "newsletter"
    for prompt in ("Suggest two titles.", "Which of those sounds more playful?"):
        result = team.run(prompt, session_id=session_id)
        result.raise_for_status()

    for message in team.get_chat_history(session_id=session_id):
        if message.content:
            print(message.role, message.content)
