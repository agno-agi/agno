"""Seed a dedicated Mem0 profile with --seed. Run again to query its memories."""

from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--seed", action="store_true", help="Write sample facts to Mem0 and exit."
    )
    args = parser.parse_args()

    from mem0 import MemoryClient

    client = MemoryClient()
    user_id = "agno-cookbook-concert"
    if args.seed:
        event = client.add(
            [
                {"role": "user", "content": "My name is John Billings."},
                {
                    "role": "user",
                    "content": "I live in New York and enjoy live concerts.",
                },
            ],
            user_id=user_id,
        )
        print("Submitted sample memories", event)
        print("Wait for processing to finish, then run without --seed.")
        raise SystemExit(0)

    page = client.get_all(filters={"user_id": user_id}, page=1, page_size=10)
    facts = [item["memory"] for item in page["results"]]
    if not facts:
        raise SystemExit("Run with --seed first and wait for processing to finish.")

    agent = Agent(
        model="openai:gpt-6.1-terra",
        dependencies={"memory": facts},
        add_dependencies_to_context=True,
    )
    agent.print_response(
        "What do you remember about where I live and my hobbies?", stream=True
    )
