"""Send a short story prompt to GPT through LiteLLM."""

from agno.agent import Agent

if __name__ == "__main__":
    from agno.models.litellm import LiteLLM

    agent = Agent(
        model=LiteLLM(id="openai/gpt-6.1-terra", temperature=None, top_p=None)
    )

    agent.print_response("Tell a two-sentence horror story.", stream=True)
