"""Use one GitHub source to search README files from two public repositories."""

from agno.knowledge.knowledge import Knowledge
from agno.knowledge.remote_content import GitHubConfig

if __name__ == "__main__":
    from agno.vectordb.qdrant import Qdrant

    github = GitHubConfig(id="github", name="Public repositories", branch="main")
    index = Qdrant(collection="readmes", location=":memory:")
    knowledge = Knowledge(vector_db=index, content_sources=[github])

    for repo in ("agno-agi/agno", "anthropics/anthropic-sdk-python"):
        before = index.get_count()
        knowledge.insert(
            remote_content=github.file("README.md", repo=repo), metadata={"repo": repo}
        )
        if index.get_count() == before:
            raise SystemExit(
                f"No sections indexed from {repo}. Check GitHub access and the embedding key."
            )

    for match in knowledge.search(
        "How do I install the Python package?", max_results=3
    ):
        print(f"{match.meta_data['repo']} — {match.content[:240]}")
