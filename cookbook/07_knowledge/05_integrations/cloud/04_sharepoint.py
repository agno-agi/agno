"""Search a file or folder in a SharePoint site’s default drive with OpenAI embeddings."""

from argparse import ArgumentParser
from os import environ

from agno.knowledge.knowledge import Knowledge
from agno.knowledge.remote_content import SharePointConfig


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("path", help="File path relative to the drive")
    parser.add_argument("--folder", action="store_true", help="Index a folder instead")
    parser.add_argument("--query", default="What changed in the latest report?")
    args = parser.parse_args()
    if not args.path.strip(" /") or (args.path.endswith("/") and not args.folder):
        parser.error("Provide a file path or use --folder with a nonempty folder name.")

    from agno.vectordb.qdrant import Qdrant

    source = SharePointConfig(
        id="sharepoint",
        name="Reports",
        hostname=environ["SHAREPOINT_HOSTNAME"],
        site_path=environ.get("SHAREPOINT_SITE_PATH"),
        tenant_id=environ["AZURE_TENANT_ID"],
        client_id=environ["AZURE_CLIENT_ID"],
        client_secret=environ["AZURE_CLIENT_SECRET"],
    )
    knowledge = Knowledge(
        vector_db=Qdrant(collection="sharepoint_reports", location=":memory:"),
        content_sources=[source],
    )
    content = (
        source.folder(args.path.rstrip("/")) if args.folder else source.file(args.path)
    )
    knowledge.insert(remote_content=content)

    matches = knowledge.search(args.query, max_results=3)
    if not matches:
        raise SystemExit(
            "No results. Check the path, read permissions and embedding key."
        )
    for match in matches:
        print(f"{match.name} — {match.content[:240]}")
