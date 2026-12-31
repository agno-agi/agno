"""Use Gemini on Vertex AI. Configure Google credentials, GOOGLE_CLOUD_PROJECT and
GOOGLE_CLOUD_LOCATION first."""

from agno.agent import Agent
from agno.models.google import Gemini

if __name__ == "__main__":
    agent = Agent(model=Gemini(id="gemini-3.7-flash", vertexai=True))

    agent.print_response("Tell a two-sentence horror story.", stream=True)
