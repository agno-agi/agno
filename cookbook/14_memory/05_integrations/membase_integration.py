"""Search a dedicated Membase Memory and cite the source of each fact."""

from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--seed",
        action="store_true",
        help="Write sample facts to the connected Memory and exit.",
    )
    args = parser.parse_args()

    from membase import Membase

    client = Membase()
    if args.seed:
        client.memories.add("I live in New York.")
        client.memories.add("I enjoy going to jazz concerts.")
        print("Submitted two facts. Run without --seed when they are searchable.")
        raise SystemExit(0)

    results = client.search(
        "Where does the user live and what music do they enjoy?", limit=10
    )
    facts = [f"[{item['memory_name']}] {item['content']}" for item in results["items"]]
    if not facts:
        raise SystemExit(
            "Run with --seed first and wait for the facts to become searchable."
        )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
When you use a fact from memory, name the Memory it came from.
""",
        dependencies={"memory": facts},
        add_dependencies_to_context=True,
    )
    agent.print_response("What music do I like and where do I live?", stream=True)
