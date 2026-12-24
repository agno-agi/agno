"""Read a PDF from Google Cloud Storage with Vertex AI.

Set GOOGLE_CLOUD_PROJECT and GOOGLE_CLOUD_LOCATION and configure
application default credentials with read access to the object.
"""

from agno.agent import Agent
from agno.media import File
from agno.models.google import Gemini

if __name__ == "__main__":
    agent = Agent(model=Gemini(id="gemini-3.7-flash", vertexai=True))

    agent.print_response(
        "What question does this paper investigate? Summarize its main finding.",
        files=[
            File(
                url="gs://cloud-samples-data/generative-ai/pdf/2312.11805v3.pdf",
                mime_type="application/pdf",
            )
        ],
    )
