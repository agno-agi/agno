"""Send a prompt to a model alias configured in Tuning Engines."""

from os import environ

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.tuning_engines import TuningEngines

    agent = Agent(
        model=TuningEngines(id=environ["TUNING_ENGINES_MODEL"]),
    )
    agent.print_response(
        "A support agent's usage doubled overnight. "
        "Give three checks using traces and usage reports to distinguish more requests from longer prompts.",
        stream=True,
    )
