"""Find a recent product launch and cite the source with one Parallel search."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.tools.parallel import ParallelTools

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[ParallelTools(enable_extract=False)],
        tool_call_limit=1,
        instructions="""\
Search once for an announcement from Parallel.
Give the product name, launch date and source URL. Flag any uncertainty.
""",
    )

    agent.print_response(
        "What did Parallel (parallel.ai) launch most recently, and when?",
        stream=True,
    )
