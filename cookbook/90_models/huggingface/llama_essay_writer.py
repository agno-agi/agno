"""Ask GPT-OSS on Hugging Face to write a short essay with a token limit."""

from agno.agent import Agent

if __name__ == "__main__":
    from agno.models.huggingface import HuggingFace

    agent = Agent(
        model=HuggingFace(id="openai/gpt-oss-120b", max_tokens=4096),
        instructions="Write a 300-word essay on the topic the reader provides.",
    )

    agent.print_response("How AI changes the way people learn.", stream=True)
