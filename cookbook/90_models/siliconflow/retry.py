"""Ask SiliconFlow for a workshop title with a bounded retry policy."""

from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "model_id", help="A model ID available to your account or server."
    )
    parser.add_argument(
        "--no-retries", action="store_true", help="Disable retries in Agno."
    )
    parser.add_argument(
        "--region",
        required=True,
        choices=["global", "china"],
        help="Match the account that issued your API key.",
    )
    args = parser.parse_args()

    from agno.models.siliconflow import Siliconflow

    endpoint = (
        "https://api.siliconflow.com/v1"
        if args.region == "global"
        else "https://api.siliconflow.cn/v1"
    )
    agent = Agent(
        model=Siliconflow(
            id=args.model_id,
            base_url=endpoint,
            # Let Agno retry without extra attempts from the SDK.
            max_retries=0,
            retries=0 if args.no_retries else 3,
            delay_between_retries=1,
            exponential_backoff=True,
        )
    )

    reply = agent.run("Suggest one short title for a watercolor workshop.")
    reply.raise_for_status()
    print(reply.content)
