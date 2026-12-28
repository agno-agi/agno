"""Save facts with --seed and ask about them after Zep has built the context."""

from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--seed", action="store_true", help="Add sample messages to Zep and exit."
    )
    args = parser.parse_args()

    from agno.tools.zep import ZepTools

    zep = ZepTools(
        user_id="agno-cookbook-listener",
        session_id="agno-cookbook-concert",
        enable_add_zep_message=False,
    )
    if args.seed:
        for message in ("I live in New York.", "I enjoy live concerts."):
            result = zep.add_zep_message(role="user", content=message)
            if result.startswith("Error"):
                raise RuntimeError(result)
            print(result)
        print("Run without --seed after Zep has processed the messages.")
        raise SystemExit(0)

    context = zep.get_zep_memory(memory_type="context")
    if context.startswith("Error"):
        raise RuntimeError(context)
    if context == "No context available.":
        raise SystemExit(
            "Run with --seed first and wait for Zep to process the messages."
        )

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[zep],
        dependencies={"memory": context},
        add_dependencies_to_context=True,
    )
    agent.print_response(
        "What do you remember about my city and interests?", stream=True
    )
