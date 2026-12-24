"""Share a signed S3 URL with Gemini.

Configure AWS credentials first. Anyone with the URL can read the file
until the link expires. Only share files you intend to send to Gemini.
"""

import boto3
from agno.agent import Agent
from agno.media import File
from agno.models.google import Gemini

if __name__ == "__main__":
    s3 = boto3.client("s3")
    url = s3.generate_presigned_url(
        "get_object",
        Params={"Bucket": "agno-public", "Key": "recipes/ThaiRecipes.pdf"},
        ExpiresIn=600,
    )

    agent = Agent(model=Gemini(id="gemini-3.7-flash"))

    agent.print_response(
        "Pick a recipe from the PDF and list its ingredients.",
        files=[File(url=url, mime_type="application/pdf")],
    )
