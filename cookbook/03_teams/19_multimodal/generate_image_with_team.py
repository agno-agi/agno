"""Have a team write an illustration brief and turn it into an image."""

from tempfile import NamedTemporaryFile

from agno.agent import Agent
from agno.team import Team
from agno.tools.openai import OpenAITools

if __name__ == "__main__":
    designer = Agent(
        name="Designer",
        model="openai:gpt-6.1-terra",
        instructions="""Write a two-sentence illustration brief.
Describe the framing, palette and light. Keep the subject and setting intact.""",
    )
    illustrator = Agent(
        name="Illustrator",
        model="openai:gpt-6.1-terra",
        instructions="""Call generate_image once.
Use the supplied scene and keep the requested style and composition.""",
        tools=[
            OpenAITools(
                enable_transcription=False,
                enable_speech_generation=False,
                stop_after_tool_call_tools=["generate_image"],
            )
        ],
        tool_choice="required",
        tool_call_limit=1,
    )
    team = Team(
        name="Picture book studio",
        model="openai:gpt-6.1-terra",
        members=[designer, illustrator],
        instructions="""Ask the Designer for a brief first.
Pass that brief verbatim to the Illustrator once.
Return the brief as the caption.""",
        tool_call_limit=2,
    )
    result = team.run("Paint a watercolor of a ginger cat asleep in a bookshop window.")
    result.raise_for_status()
    if not result.images or not result.images[0].content:
        raise SystemExit("The image tool returned no image. Check the tool output.")
    with NamedTemporaryFile(suffix=".png", delete=False) as output:
        output.write(result.images[0].content)
    print("Image saved to", output.name)
    print(result.content)
