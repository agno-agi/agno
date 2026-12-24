"""Route questions to a language specialist and return the answer directly."""

from agno.agent import Agent
from agno.team import Team, TeamMode


def specialist(language: str) -> Agent:
    return Agent(
        name=language,
        id=language.lower(),
        role=f"Answer questions in {language}.",
        instructions=f"Reply in {language}, even if the question is in another language.",
        model="openai:gpt-6.1-terra",
    )


team = Team(
    name="Language desk",
    mode=TeamMode.route,
    determine_input_for_members=False,
    model="openai:gpt-6.1-terra",
    members=[
        specialist("English"),
        specialist("Spanish"),
        specialist("Japanese"),
        specialist("French"),
        specialist("German"),
        specialist("Chinese"),
    ],
    instructions="""\
Route each question to the specialist for the language of the question.
Route other languages to the English specialist.
""",
)


if __name__ == "__main__":
    team.print_response("¿Por qué cambia de color el cielo al atardecer?", stream=True)
