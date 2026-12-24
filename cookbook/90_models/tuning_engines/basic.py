"""Send a prompt to a model alias configured in Tuning Engines."""

from os import getenv

from agno.agent import Agent
from agno.models.tuning_engines import TuningEngines

if __name__ == "__main__":
    agent = Agent(
        model=TuningEngines(id=getenv("TUNING_ENGINES_MODEL", "gpt-5.6-luna")),
    )
    agent.print_response(
        "A support agent's usage doubled overnight. "
        "How would I use traces and usage reports to investigate?",
        stream=True,
    )
