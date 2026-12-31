"""Assess what a study can conclude from a single group."""

from agno.agent import Agent
from agno.models.deepseek import DeepSeek

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        reasoning_model=DeepSeek(id="deepseek-v4-flash"),
    )
    agent.print_response(
        "Critique the methodology and identify a possible confounder in this abstract. "
        "Propose a stronger study design. Abstract: Thirty students at one school used "
        "a new mathematics teaching method for one semester. Test scores rose 15% over "
        "the previous semester. We conclude the method improves performance for all "
        "high school students.",
        stream=True,
    )
