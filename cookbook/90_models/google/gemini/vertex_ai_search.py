"""Search a Vertex AI data store with Gemini. Set GOOGLE_CLOUD_PROJECT,
GOOGLE_CLOUD_LOCATION and VERTEX_DATASTORE_ID and configure Google credentials."""

from os import environ

from agno.agent import Agent
from agno.models.google import Gemini

if __name__ == "__main__":
    datastore_id = (
        f"projects/{environ['GOOGLE_CLOUD_PROJECT']}/locations/global/"
        f"collections/default_collection/dataStores/{environ['VERTEX_DATASTORE_ID']}"
    )

    agent = Agent(
        model=Gemini(
            id="gemini-3.7-flash",
            vertexai_search=True,
            vertexai_search_datastore=datastore_id,
            vertexai=True,
        )
    )

    agent.print_response(
        "What are our company's policies regarding remote work?", stream=True
    )
