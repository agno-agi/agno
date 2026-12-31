"""Route a question by language and return the chosen member's reply directly."""

from agno.agent import Agent
from agno.team import Team, TeamMode

english = Agent(
    name="English speaker",
    id="english",
    model="openai:gpt-6.1-terra",
    role="Give one full sentence in English.",
)
spanish = Agent(
    name="Spanish speaker",
    id="spanish",
    model="openai:gpt-6.1-terra",
    role="Give one full sentence in Spanish.",
)
japanese = Agent(
    name="Japanese speaker",
    id="japanese",
    model="openai:gpt-6.1-terra",
    role="Give one full sentence in Japanese.",
)

team = Team(
    mode=TeamMode.route,
    model="openai:gpt-6.1-terra",
    members=[english, spanish, japanese],
    determine_input_for_members=False,
    instructions="""\
Choose one speaker who matches the language of the question.
Use the English speaker for other languages.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    team.print_response("What is the capital of France?", stream=True)
    team.print_response("¿Cuál es la capital de Francia?", stream=True)
    team.print_response("フランスの首都はどこですか？", stream=True)
