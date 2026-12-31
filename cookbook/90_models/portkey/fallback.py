"""Configure a second Portkey model to try if the first route fails."""

from os import environ, getenv

from agno.agent import Agent

if __name__ == "__main__":
    from agno.models.portkey import Portkey

    if getenv("PORTKEY_VIRTUAL_KEY"):
        raise SystemExit("Unset PORTKEY_VIRTUAL_KEY to use catalog routing.")

    primary = environ["PORTKEY_MODEL_ID"]
    fallback = environ["PORTKEY_FALLBACK_MODEL_ID"]
    if primary == fallback:
        raise SystemExit("Choose two different model IDs from your Portkey catalog.")

    # Portkey decides whether to send the same request to the second provider.
    agent = Agent(
        model=Portkey(
            id=primary,
            portkey_api_key=environ["PORTKEY_API_KEY"],
            config={
                "strategy": {"mode": "fallback"},
                "targets": [
                    {"override_params": {"model": primary}},
                    {"override_params": {"model": fallback}},
                ],
            },
        )
    )
    agent.print_response("Suggest three names for a neighborhood book club.")
