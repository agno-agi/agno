"""Generate a short greeting with Gandr and save the returned MP3."""

from argparse import ArgumentParser
from os import getenv
from pathlib import Path

from agno.agent import Agent
from agno.tools.gandr import GandrTools

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--generate", action="store_true", help="Call OpenAI and Gandr."
    )
    args = parser.parse_args()
    output = Path("tmp/greeting.mp3")

    if not args.generate:
        print(f"Preview: use --generate to create {output} with OpenAI and Gandr.")
    else:
        if output.exists():
            parser.error(
                f"{output} already exists. Choose a new path or move the file."
            )
        if not getenv("OPENAI_API_KEY") or not getenv("GANDR_API_KEY"):
            parser.error("Set OPENAI_API_KEY and GANDR_API_KEY to generate speech.")

        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[GandrTools()],
            tool_call_limit=1,
        )
        result = agent.run(
            "Use text_to_speech to say 'Welcome to Gandr.' in MP3 format."
        )
        result.raise_for_status()
        if (
            not result.audio
            or not result.audio[0].content
            or result.audio[0].format != "mp3"
        ):
            raise RuntimeError("Gandr did not return an MP3 greeting.")

        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("xb") as file:
            file.write(result.audio[0].content)
        print(f"Saved the greeting to {output}")
