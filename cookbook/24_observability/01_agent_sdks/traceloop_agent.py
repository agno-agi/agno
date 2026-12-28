"""Compare batched and immediate trace export for the same question."""

import argparse
from os import getenv

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--no-batch", action="store_true", help="Export each span as it finishes."
    )
    args = parser.parse_args()
    if not getenv("TRACELOOP_API_KEY") or not getenv("OPENAI_API_KEY"):
        raise SystemExit("Set TRACELOOP_API_KEY and OPENAI_API_KEY.")

    from traceloop.sdk import Traceloop

    app = "agno_dev" if args.no_batch else "agno_agent"
    Traceloop.init(app_name=app, disable_batch=args.no_batch)

    from agno.agent import Agent

    agent = Agent(name="Assistant", model="openai:gpt-6.1-terra")
    response = agent.run("What is the capital of France? Answer in one sentence.")
    response.raise_for_status()
    print("Trace application:", app)
    print(response.content)
