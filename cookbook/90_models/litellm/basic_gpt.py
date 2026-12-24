"""Send a short story prompt to GPT through LiteLLM."""

from agno.agent import Agent

if __name__ == "__main__":
    from agno.models.litellm import LiteLLM

    openai_agent = Agent(model=LiteLLM(id="openai/gpt-5.6-luna", name="LiteLLM"))

    openai_agent.print_response("Tell a two-sentence horror story.", stream=True)
