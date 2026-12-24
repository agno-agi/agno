"""Inspect a public repository in a new or reused Antigravity environment."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.google import GeminiInteractions

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--environment-id", help="Reuse an environment from this demo.")
    args = parser.parse_args()

    environment = args.environment_id or {
        "type": "remote",
        "sources": [
            {
                "type": "repository",
                "source": "https://github.com/agno-agi/agno",
                "target": "/workspace/agno",
            }
        ],
    }
    model = GeminiInteractions(
        agent="antigravity-preview-09-2026",
        environment=environment,
    )
    agent = Agent(model=model)
    response = agent.run(
        "Read only the filenames in /workspace/agno/cookbook. "
        "Name three folders for a developer learning Agno. "
        "Do not execute project code or change files."
    )
    response.raise_for_status()
    print(response.content)

    if not args.environment_id:
        interaction_id = (response.model_provider_data or {}).get("interaction_id")
        if not interaction_id:
            raise RuntimeError("No interaction ID was returned.")
        interaction = model.get_client().interactions.get(id=interaction_id)
        if not interaction.environment_id:
            raise RuntimeError("No remote environment ID was returned.")
        print("Environment ID for reuse:", interaction.environment_id)
