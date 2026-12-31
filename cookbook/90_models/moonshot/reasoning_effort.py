"""Choose Kimi K3's reasoning effort for a river crossing puzzle."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.moonshot import MoonShot

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--effort", choices=("low", "high", "max"), default="high")
    args = parser.parse_args()

    agent = Agent(model=MoonShot(id="kimi-k3", reasoning_effort=args.effort))
    prompt = (
        "A farmer needs to cross a river with a fox, a chicken and a sack of grain. "
        "The boat only fits the farmer and one item. The fox cannot be left alone with "
        "the chicken, and the chicken cannot be left alone with the grain. "
        "Provide a step-by-step solution."
    )
    agent.print_response(prompt, stream=True, show_full_reasoning=True)
