"""Ask MiniMax H3 for a five-second clip and print its video URL."""

from os import getenv

from agno.agent import Agent

if __name__ == "__main__":
    if not getenv("OPENAI_API_KEY") or not getenv("MINIMAX_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY and MINIMAX_API_KEY.")

    from agno.tools.minimax import MiniMaxTools

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[
            MiniMaxTools(
                model="MiniMax-H3",
                region="global_en",
                stop_after_tool_call_tools=["generate_video"],
            )
        ],
        tool_choice="required",
        tool_call_limit=1,
        send_media_to_model=False,
    )
    response = agent.run(
        "Generate a five-second 16:9 video of a paper boat crossing a moonlit lake."
    )
    response.raise_for_status()
    if not response.videos or not response.videos[0].url:
        raise SystemExit("No MiniMax video URL. Check the task before retrying.")
    print(response.videos[0].url)
