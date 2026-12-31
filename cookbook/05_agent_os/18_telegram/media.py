"""
Send and Receive Media through Telegram
=======================================

Use Gemini to understand photos, voice notes, audio, video, and documents
received from Telegram. Generated images and audio are returned as Agno media
artifacts that the Telegram interface sends back to the chat automatically.

Prerequisites: TELEGRAM_TOKEN, TELEGRAM_WEBHOOK_SECRET_TOKEN, GOOGLE_API_KEY, OPENAI_API_KEY, ELEVEN_LABS_API_KEY, the `agno[telegram,elevenlabs,google]` extras and openai
Run: .venvs/demo/bin/python cookbook/05_agent_os/18_telegram/media.py
Try in Telegram: Send a photo and ask for a description, then ask for an image or a short sound effect
"""

from os import getenv

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    if getenv("APP_ENV", "").lower() == "development":
        raise ValueError("Unset APP_ENV so Telegram verifies webhook requests.")
    if not getenv("TELEGRAM_WEBHOOK_SECRET_TOKEN"):
        raise ValueError(
            "Set TELEGRAM_WEBHOOK_SECRET_TOKEN and register it with Telegram."
        )
    if not getenv("TELEGRAM_TOKEN"):
        raise ValueError("Set TELEGRAM_TOKEN before starting the bot.")

    from agno.models.google import Gemini
    from agno.os.interfaces.telegram import Telegram
    from agno.tools.eleven_labs import ElevenLabsTools
    from agno.tools.openai import OpenAITools

    db = SqliteDb(
        id="telegram-media-db",
        db_file="tmp/telegram_media.db",
    )

    media_agent = Agent(
        id="telegram-media-agent",
        name="Telegram Media Agent",
        model=Gemini(id="gemini-3.5-flash"),
        db=db,
        tools=[
            OpenAITools(
                enable_transcription=False,
                enable_speech_generation=False,
                image_model="gpt-image-2.6-flare",
                image_size="1024x1024",
                image_quality="auto",
            ),
            ElevenLabsTools(
                enable_get_voices=False,
                enable_generate_sound_effect=True,
                enable_text_to_speech=True,
            ),
        ],
        instructions="""Help users understand the photos, audio, video, and documents they send.
Use generate_image when a user asks you to generate an image.
Use text_to_speech when a user asks you to read text aloud.
Use generate_sound_effect when a user asks for a sound effect.
After using a media tool, briefly describe what you created.""",
        add_history_to_context=True,
        num_history_runs=3,
    )

    agent_os = AgentOS(
        id="telegram-media-os",
        description="AgentOS serving a multimodal Telegram assistant.",
        agents=[media_agent],
        interfaces=[
            Telegram(
                agent=media_agent,
                prefix="/telegram",
            )
        ],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
