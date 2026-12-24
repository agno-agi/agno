"""Search one public GitHub README and one S3 object in the same index."""

from argparse import ArgumentParser
from os import chdir, environ
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.knowledge.knowledge import Knowledge
from agno.knowledge.remote_content import GitHubConfig, S3Config

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("key", help="A single S3 object key, such as guides/setup.md")
    parser.add_argument("--query", default="How do I set up Agno?")
    args = parser.parse_args()
    if not args.key.strip() or args.key.endswith("/"):
        parser.error("Provide one S3 object key.")

    from agno.vectordb.qdrant import Qdrant

    github = GitHubConfig(id="github", name="Agno", repo="agno-agi/agno", branch="main")
    s3 = S3Config(
        id="s3",
        name="Guides",
        bucket_name=environ["AWS_S3_BUCKET"],
        region=environ.get("AWS_REGION", "us-east-1"),
    )
    index = Qdrant(collection="guides", location=":memory:")
    knowledge = Knowledge(vector_db=index, content_sources=[github, s3])

    knowledge.insert(
        remote_content=github.file("README.md"), metadata={"source": "GitHub"}
    )
    sections = index.get_count()
    if not sections:
        raise SystemExit(
            "No GitHub sections indexed. Check access and the embedding key."
        )

    # S3 stages downloads under storage/ in the current directory.
    working_dir = Path.cwd()
    with TemporaryDirectory() as tmp:
        try:
            chdir(tmp)
            knowledge.insert(
                remote_content=s3.file(args.key), metadata={"source": "S3"}
            )
        finally:
            chdir(working_dir)
    if index.get_count() == sections:
        raise SystemExit("No S3 sections indexed. Check the key and read permissions.")

    for match in knowledge.search(args.query, max_results=3):
        print(f"{match.meta_data['source']} / {match.name} — {match.content[:240]}")
