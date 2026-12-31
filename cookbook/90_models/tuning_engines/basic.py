"""Send a prompt to a model alias configured in Tuning Engines."""

from os import getenv

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.tuning_engines import TuningEngines

    alias = getenv("TUNING_ENGINES_MODEL")
    if not alias:
        raise SystemExit("Set TUNING_ENGINES_MODEL to an enabled deployment alias.")

    agent = Agent(model=TuningEngines(id=alias))
    agent.print_response(
        "A support agent's usage doubled overnight. "
        "Give three checks using traces and usage reports to distinguish more requests from longer prompts.",
        stream=True,
    )
