"""Find recent AI news with GPT-OSS through Hugging Face."""

from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    args = parser.parse_args()

    from agno.models.huggingface import HuggingFace
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=HuggingFace(id="openai/gpt-oss-120b", max_tokens=4096, temperature=0),
        tools=[WebSearchTools(enable_news=False, fixed_max_results=3)],
        instructions="""\
Search the web for a recent news story about artificial intelligence.
Summarize it in two sentences. Include a publication date and a source URL.
If you cannot verify the date, say so.
""",
    )
    question = "What is new in AI?"
    agent.print_response(question, stream=args.stream)
