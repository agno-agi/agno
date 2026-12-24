"""Compare a native Gemini image response with an OpenAI image tool in WhatsApp."""

import argparse

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.os.interfaces.whatsapp import Whatsapp
from fastapi import FastAPI


def create_app(backend: str) -> FastAPI:
    if backend == "gemini":
        from agno.models.google import Gemini

        artist = Agent(
            id="gemini-artist",
            add_history_to_context=True,
            num_history_runs=3,
            model=Gemini(
                id="gemini-3-pro-image", response_modalities=["TEXT", "IMAGE"]
            ),
            instructions="Illustrate the user's prompt and include a short caption.",
        )
    elif backend == "openai":
        from agno.tools.openai import OpenAITools

        artist = Agent(
            id="openai-artist",
            add_history_to_context=True,
            num_history_runs=3,
            model="openai:gpt-6.1-terra",
            tools=[
                OpenAITools(
                    enable_transcription=False,
                    enable_speech_generation=False,
                )
            ],
            instructions="""Call generate_image once when the user asks for an illustration.
Describe the returned image in one sentence.""",
        )
    else:
        raise ValueError("Choose gemini or openai.")

    return AgentOS(
        db=SqliteDb(db_file=f"tmp/whatsapp_{backend}_images.db"),
        agents=[artist],
        interfaces=[Whatsapp(agent=artist, media_timeout=60)],
    ).get_app()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backend", choices=["gemini", "openai"])
    args = parser.parse_args()
    uvicorn.run(create_app(args.backend), host="127.0.0.1", port=7777)
