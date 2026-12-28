"""Explore the Smallest Pro voices and use a selected voice for a short greeting."""

import argparse
import json
import os
from tempfile import NamedTemporaryFile

from agno.agent import Agent
from agno.tools.smallest import SmallestTools

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--voice", help="Use a voice ID from the catalog to read the greeting"
    )
    args = parser.parse_args()
    if not os.getenv("SMALLEST_API_KEY"):
        raise SystemExit("Set SMALLEST_API_KEY to access the voice catalog.")

    if not args.voice:
        catalog = SmallestTools(enable_text_to_speech=False).get_voices()
        if catalog.startswith("Error:"):
            raise SystemExit(catalog)
        print(json.dumps(json.loads(catalog), indent=2))
    else:
        if not os.getenv("OPENAI_API_KEY"):
            raise SystemExit("Set OPENAI_API_KEY for the agent.")
        tools = SmallestTools(
            voice_id=args.voice,
            model="lightning_v3.1_pro",
            enable_get_voices=False,
            stop_after_tool_call_tools=["text_to_speech"],
        )
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[tools],
            tool_choice="required",
            tool_call_limit=1,
            instructions="""Call text_to_speech once with the exact greeting.
Leave the voice ID unset so the toolkit uses the selected voice.""",
        )
        result = agent.run(
            "Welcome to the aviation museum. Our tour begins in the east hall."
        )
        result.raise_for_status()
        if not result.audio or not result.audio[0].content:
            raise SystemExit(f"No audio returned. {result.content}")
        with NamedTemporaryFile(suffix=".wav", delete=False) as output:
            output.write(result.audio[0].content)
        print("Greeting saved to", output.name)
