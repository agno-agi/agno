"""Request a Claude beta on Vertex AI and compare it with the default request."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.vertexai.claude import Claude

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--without-beta", action="store_true", help="Omit the beta flag."
    )
    args = parser.parse_args()

    betas = None if args.without_beta else ["context-management-2025-06-27"]
    agent = Agent(model=Claude(id="claude-sonnet-4-6", betas=betas))

    print("Requested betas:", betas or [])
    reply = agent.run(
        "Suggest a short day hike in the Catskills. Include the trail name and distance."
    )
    reply.raise_for_status()
    print(reply.content)
