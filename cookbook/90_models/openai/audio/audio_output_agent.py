"""Keep a two-turn conversation in memory and save each reply separately."""

from base64 import b64decode
from tempfile import NamedTemporaryFile

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.models.openai import OpenAIChat

if __name__ == "__main__":
    agent = Agent(
        model=OpenAIChat(
            id="gpt-audio",
            modalities=["text", "audio"],
            audio={"voice": "sage", "format": "wav"},
        ),
        db=InMemoryDb(),
        add_history_to_context=True,
    )
    prompts = ("Tell me a five-second scary story.", "What happens in the sequel?")
    for turn, prompt in enumerate(prompts, start=1):
        reply = agent.run(prompt)
        reply.raise_for_status()
        if not reply.response_audio or not reply.response_audio.content:
            raise RuntimeError(f"No audio returned for turn {turn}.")

        data = b64decode(reply.response_audio.content, validate=True)
        with NamedTemporaryFile(
            prefix=f"story-{turn}-", suffix=".wav", delete=False
        ) as output:
            output.write(data)
        print(f"Turn {turn} saved to {output.name}")
