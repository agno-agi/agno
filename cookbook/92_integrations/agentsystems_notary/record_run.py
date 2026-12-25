"""Preview an audit trail before opting in to S3 and permanent public writes."""

import argparse
from os import environ
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Call Claude, store a run summary in S3 and publish a signed receipt on Arweave.",
    )
    args = parser.parse_args()
    question = "What is the capital of France?"
    print("Sample question:", question)
    print("S3 receives the captured run summary, including the question and answer.")
    print("Arweave receives a public, permanent hash, namespace and metadata.")
    if not args.publish:
        print("Preview only. No requests made. Read the setup before using --publish.")
        return

    for name in (
        "ANTHROPIC_API_KEY",
        "ORG_AWS_S3_BUCKET_NAME",
        "ORG_AWS_S3_ACCESS_KEY_ID",
        "ORG_AWS_S3_SECRET_ACCESS_KEY",
        "ORG_AWS_S3_REGION",
        "ARWEAVE_PRIVATE_KEY_PATH",
        "NOTARY_NAMESPACE",
    ):
        if not environ.get(name, "").strip():
            parser.error(f"Set {name} before publishing.")
    key = Path(environ["ARWEAVE_PRIVATE_KEY_PATH"])
    if not key.is_file():
        parser.error("ARWEAVE_PRIVATE_KEY_PATH must identify an existing signing key.")

    from agentsystems_notary import (
        AgnoNotary,
        ArweaveHashStorage,
        AwsS3StorageConfig,
        LocalKeySignerConfig,
        RawPayloadStorage,
    )
    from agno.agent import Agent
    from agno.models.anthropic import Claude

    storage = AwsS3StorageConfig(
        bucket_name=environ["ORG_AWS_S3_BUCKET_NAME"],
        aws_access_key_id=environ["ORG_AWS_S3_ACCESS_KEY_ID"],
        aws_secret_access_key=environ["ORG_AWS_S3_SECRET_ACCESS_KEY"],
        aws_region=environ["ORG_AWS_S3_REGION"],
    )
    receipt = ArweaveHashStorage(
        namespace=environ["NOTARY_NAMESPACE"],
        signer=LocalKeySignerConfig(private_key_path=str(key)),
    )
    notary = AgnoNotary(
        raw_payload_storage=RawPayloadStorage(storage=storage),
        hash_storage=[receipt],
    )
    agent = Agent(
        model=Claude(id="claude-sonnet-4-5-20250929"),
        **notary.get_hooks(),
    )
    reply = agent.run(question)
    reply.raise_for_status()
    print(reply.content)
    print("Check the stored summary and verify the receipt separately.")


if __name__ == "__main__":
    main()
