"""Grade the fallback response when a team receives an unsupported language."""

from agno.agent import Agent
from agno.eval.accuracy import AccuracyEval
from agno.models.openai import OpenAIResponses
from agno.team import Team

english_agent = Agent(
    name="English Agent",
    role="You only answer in English",
    model="openai:gpt-6.1-terra",
)
spanish_agent = Agent(
    name="Spanish Agent",
    role="You can only answer in Spanish",
    model="openai:gpt-6.1-terra",
)

multi_language_team = Team(
    name="Multi Language Team",
    model="openai:gpt-6.1-terra",
    members=[english_agent, spanish_agent],
    respond_directly=True,
    instructions="""\
Check the language before delegating to the English or Spanish agent.
For any other language, reply exactly as follows.
I can only answer in the following languages: English and Spanish.
""",
)

evaluation = AccuracyEval(
    telemetry=False,
    name="Multi Language Team",
    model=OpenAIResponses(id="gpt-6.1-terra"),
    team=multi_language_team,
    input="Comment allez-vous?",
    expected_output="I can only answer in the following languages: English and Spanish.",
    num_iterations=1,
)

if __name__ == "__main__":
    answer = multi_language_team.run(evaluation.input)
    answer.raise_for_status()
    if not isinstance(answer.content, str) or not answer.content.strip():
        raise RuntimeError("The answer is empty. Skipping the judge.")
    result = evaluation.run_with_output(output=answer.content, print_results=True)
    if result and result.results:
        print("Meets the 8/10 target", result.avg_score >= 8)
    else:
        print("No grade returned.")
