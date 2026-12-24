"""Give an agent one Vertex AI video tool and save the returned clip."""

import os
from tempfile import NamedTemporaryFile

from agno.agent import Agent
from agno.tools.models.gemini import GeminiTools

if __name__ == "__main__":
    for key in [
        "OPENAI_API_KEY",
        "GOOGLE_CLOUD_PROJECT",
        "GOOGLE_CLOUD_LOCATION",
        "VEO_MODEL_ID",
    ]:
        if not os.getenv(key):
            raise SystemExit(f"Set {key} before running this example.")

    tools = GeminiTools(
        vertexai=True,
        video_generation_model=os.environ["VEO_MODEL_ID"],
        enable_generate_image=False,
        stop_after_tool_call_tools=["generate_video"],
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[tools],
        tool_choice="required",
        tool_call_limit=1,
        instructions="""Use generate_video once for the requested scene.
Keep the camera still and the clip silent.""",
    )
    result = agent.run("Show a paper boat drifting under a stone bridge at sunrise.")
    result.raise_for_status()
    if not result.videos or not result.videos[0].content:
        raise SystemExit(f"No video returned. {result.content}")

    with NamedTemporaryFile(suffix=".mp4", delete=False) as output:
        output.write(result.videos[0].content)
    print("Video saved to", output.name)
