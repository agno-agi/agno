"""Recall Mnemoverse notes and send feedback only for notes you select."""

from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--seed", action="store_true", help="Write sample notes to Mnemoverse and exit."
    )
    args = parser.parse_args()

    from mnemoverse import MnemoClient

    domain = "agno-cookbook"
    with MnemoClient() as client:
        if args.seed:
            for note in (
                "My name is John Billings.",
                "I live in New York.",
                "I enjoy concerts.",
            ):
                client.write(note, domain=domain)
            print("Submitted three notes. Run without --seed to recall them.")
            raise SystemExit(0)

        recalled = client.recent(domain=domain, limit=10)
        if not recalled.items:
            raise SystemExit("Run with --seed first and wait for the notes to appear.")
        agent = Agent(
            model="openai:gpt-6.1-terra",
            dependencies={"memory": [item.content for item in recalled.items]},
            add_dependencies_to_context=True,
        )
        agent.print_response("What do you know about me?", stream=True)

        for number, item in enumerate(recalled.items, 1):
            print(f"{number}. {item.content}")
        raw = input("Numbers of helpful memories (comma-separated, blank to skip): ")
        picked = {int(value) for value in raw.split(",") if value.strip().isdecimal()}
        helpful = [
            item.atom_id
            for number, item in enumerate(recalled.items, 1)
            if number in picked
        ]
        if helpful:
            client.feedback(atom_ids=helpful, outcome=1.0, domain=domain)
            print("Rated memories", len(helpful))
