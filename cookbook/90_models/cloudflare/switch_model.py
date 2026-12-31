"""Choose a Cloudflare Workers AI model by binding, full route or model string."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.cloudflare import Cloudflare

GEMMA = "@cf/google/gemma-4-26b-a4b-it"

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--route",
        choices=["default", "binding", "full", "string"],
        default="binding",
        help="Use the default Llama model or select Gemma in one of three ways.",
    )
    args = parser.parse_args()

    model: Cloudflare | str
    if args.route == "default":
        model = Cloudflare()
    elif args.route == "full":
        model = Cloudflare(id=f"workers-ai/{GEMMA}")
    elif args.route == "string":
        model = f"cloudflare:{GEMMA}"
    else:
        # Agno adds the workers-ai/ prefix to a catalog binding.
        model = Cloudflare(id=GEMMA)

    agent = Agent(model=model)
    agent.print_response("Say hello in five words.")
