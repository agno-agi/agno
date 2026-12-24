"""Search an S3 object or prefix with OpenAI embeddings."""

from argparse import ArgumentParser
from os import chdir, environ
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.knowledge.knowledge import Knowledge
from agno.knowledge.remote_content import S3Config


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("path", help="File path relative to the bucket")
    parser.add_argument("--folder", action="store_true", help="Index a folder instead")
    parser.add_argument("--query", default="What changed in the latest report?")
    args = parser.parse_args()
    if not args.path.strip(" /") or (args.path.endswith("/") and not args.folder):
        parser.error("Provide a file path or use --folder with a nonempty folder name.")

    from agno.vectordb.qdrant import Qdrant

    source = S3Config(
        id="s3",
        name="Reports",
        bucket_name=environ["AWS_S3_BUCKET"],
        region=environ.get("AWS_REGION", "us-east-1"),
    )
    knowledge = Knowledge(
        vector_db=Qdrant(collection="s3_reports", location=":memory:"),
        content_sources=[source],
    )
    content = (
        source.folder(args.path.rstrip("/") + "/")
        if args.folder
        else source.file(args.path)
    )
    # S3 stages downloads under storage/ in the current directory.
    working_dir = Path.cwd()
    with TemporaryDirectory() as tmp:
        try:
            chdir(tmp)
            knowledge.insert(remote_content=content)
        finally:
            chdir(working_dir)

    matches = knowledge.search(args.query, max_results=3)
    if not matches:
        raise SystemExit(
            "No results. Check the path, read permissions and embedding key."
        )
    for match in matches:
        print(f"{match.name} — {match.content[:240]}")
