"""Ask an agent to compare two drinks using a local coffee guide."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.tools.docling import DoclingTools
    from paths import sample_path

    guide = sample_path("markdown")
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[DoclingTools(include_tools=["convert_to_markdown"])],
        instructions="""\
Read the supplied guide with Docling.
Use only the guide to compare the ingredients and serving sizes.
""",
    )
    agent.print_response(f"How does a cappuccino differ from a latte? Guide: {guide}")
