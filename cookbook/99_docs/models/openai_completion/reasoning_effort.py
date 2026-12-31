"""Set the reasoning effort for a comparison backed by web search."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.utils import get_model
from agno.run.agent import RunContentEvent, RunErrorEvent

if __name__ == "__main__":
    from agno.tools.websearch import WebSearchTools

    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--effort", choices=("low", "medium", "high"), default="high")
    effort = parser.parse_args().effort

    model = get_model("openai-chat:gpt-5.4-mini")
    if model is None or not hasattr(model, "reasoning_effort"):
        raise RuntimeError("Choose a model that supports reasoning effort.")
    model.reasoning_effort = effort
    agent = Agent(
        model=model,
        tools=[WebSearchTools(enable_news=False)],
        instructions="""\
Search each company's website for its latest annual report.
Compare their main products in a short table. Cite the source URLs.
If a source is missing, say which information you could not verify.
""",
    )
    print("Requested reasoning effort:", effort)
    for event in agent.run("Compare NVIDIA and Tesla.", stream=True):
        if isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)
        if isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
    print()
