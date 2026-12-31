"""Ground an answer with Parallel web search through Vertex AI.

Configure application default credentials, GOOGLE_CLOUD_PROJECT and
GOOGLE_CLOUD_LOCATION. Use PARALLEL_API_KEY or a Marketplace subscription.
"""

from agno.agent import Agent
from agno.models.google import Gemini

if __name__ == "__main__":
    agent = Agent(
        model=Gemini(id="gemini-3.7-flash", vertexai=True, parallel_search=True),
        add_datetime_to_context=True,
    )
    agent.print_response(
        "Find two recent NASA astronomy announcements. "
        "Give the date, main observation and source link for each.",
        stream=True,
    )
