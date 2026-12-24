"""Pass a service account to Gemini on Vertex AI. Set GOOGLE_APPLICATION_CREDENTIALS
to a local service account file and GOOGLE_CLOUD_PROJECT to your project ID."""

from os import environ

from agno.agent import Agent
from agno.models.google import Gemini
from google.oauth2 import service_account

if __name__ == "__main__":
    credentials = service_account.Credentials.from_service_account_file(
        environ["GOOGLE_APPLICATION_CREDENTIALS"],
        scopes=["https://www.googleapis.com/auth/cloud-platform"],
    )

    model = Gemini(
        id="gemini-3.7-flash",
        vertexai=True,
        project_id=environ["GOOGLE_CLOUD_PROJECT"],
        location="us-central1",
        credentials=credentials,
    )

    agent = Agent(model=model)

    agent.print_response(
        "Explain how explicit credentials help in production environments.", stream=True
    )
