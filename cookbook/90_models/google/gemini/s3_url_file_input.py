"""Share a signed S3 URL with Gemini.

Set S3_BUCKET and S3_PDF_KEY for a demo PDF and configure AWS credentials.
Anyone with the link can read the file until it expires. Only share files
you intend to send to Gemini.
"""

from os import environ

from agno.agent import Agent
from agno.media import File
from agno.models.google import Gemini

if __name__ == "__main__":
    import boto3
    from botocore.config import Config

    bucket = environ["S3_BUCKET"]
    key = environ["S3_PDF_KEY"]
    s3 = boto3.client("s3", config=Config(signature_version="s3v4"))
    url = s3.generate_presigned_url(
        "get_object",
        Params={"Bucket": bucket, "Key": key},
        ExpiresIn=600,
    )

    agent = Agent(model=Gemini(id="gemini-3.7-flash"))

    response = agent.run(
        "Summarize the PDF and list three important details.",
        files=[File(url=url, mime_type="application/pdf")],
    )
    response.raise_for_status()
    print(response.content)
