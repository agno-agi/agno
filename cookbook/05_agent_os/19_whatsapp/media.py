"""
Receive and Return WhatsApp Media
=================================

Use one multimodal Agent for inbound WhatsApp images, video, audio, and
documents. Image and video generation tools return media artifacts that the
interface uploads and sends back through the WhatsApp Cloud API.

Prerequisites: GOOGLE_API_KEY, FAL_KEY, FAL_API_KEY, fal-client, and WhatsApp credentials
Run: .venvs/demo/bin/python cookbook/05_agent_os/19_whatsapp/media.py
Try: Send an image for analysis, or ask for a generated image or short video
"""

from os import getenv

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.models.google import Gemini
    from agno.os.interfaces.whatsapp import Whatsapp
    from agno.run.base import RunStatus
    from agno.tools.fal import FalTools
    from agno.tools.function import ToolResult

    for name in (
        "WHATSAPP_ACCESS_TOKEN",
        "WHATSAPP_PHONE_NUMBER_ID",
        "WHATSAPP_VERIFY_TOKEN",
        "WHATSAPP_APP_SECRET",
    ):
        if not getenv(name, "").strip():
            raise ValueError(f"Set {name} before starting the WhatsApp server.")

    db = SqliteDb(
        id="whatsapp-media-db",
        db_file="tmp/whatsapp_media.db",
    )

    image_agent = Agent(
        model=Gemini(id="gemini-3.1-flash-image", response_modalities=["TEXT", "IMAGE"])
    )

    async def generate_image(prompt: str) -> ToolResult:
        """Create a still image for the requested scene."""
        result = await image_agent.arun(prompt)
        if result.status != RunStatus.completed or not result.images:
            return ToolResult(content="No image was returned.")
        return ToolResult(content="Image ready.", images=result.images)

    media_agent = Agent(
        id="whatsapp-media-agent",
        name="WhatsApp Media Agent",
        model=Gemini(id="gemini-3.5-flash"),
        db=db,
        tools=[
            generate_image,
            FalTools(model="fal-ai/hunyuan-video"),
        ],
        add_history_to_context=True,
        num_history_runs=3,
        instructions="""\
Describe the images, video, audio or documents the user sends.
Use generate_image only for an explicit request for a still image.
Use generate_media only when asked for a short video.
Keep the accompanying text brief.
""",
    )

    agent_os = AgentOS(
        id="whatsapp-media-os",
        description="A multimodal AgentOS that receives and returns WhatsApp media.",
        agents=[media_agent],
        interfaces=[
            Whatsapp(
                agent=media_agent,
                media_timeout=60,
            )
        ],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
