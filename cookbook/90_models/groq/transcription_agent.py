"""Transcribe a public recording with Groq and print the original words."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools import tool

if __name__ == "__main__":
    from agno.tools.models.groq import GroqTools

    recording = "https://agno-public.s3.amazonaws.com/demo_data/sample_conversation.wav"
    groq = GroqTools()

    # Bind the recording here so the model cannot choose another file or URL.
    @tool(stop_after_tool_call=True)
    def transcribe_recording() -> str:
        """Transcribe the sample conversation in the original language."""
        return groq.transcribe_audio(recording)

    agent = Agent(
        model=OpenAIResponses(id="gpt-6.1-terra", parallel_tool_calls=False),
        tools=[transcribe_recording],
        tool_choice="required",
    )
    run = agent.run("Transcribe the sample conversation.")
    run.raise_for_status()

    if not run.tools or run.tools[0].tool_call_error:
        raise RuntimeError("The transcription tool did not complete.")
    transcript = run.tools[0].result
    if not transcript or transcript.startswith("Failed to transcribe audio source"):
        raise RuntimeError("Groq returned no transcript.")
    print(transcript)
