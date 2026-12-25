"""Find the trial policy in a temporary collection using a category filter."""

from agno.knowledge.knowledge import Knowledge
from agno.vectordb.chroma import ChromaDb

if __name__ == "__main__":
    knowledge = Knowledge(
        vector_db=ChromaDb(collection="trial_policies", persistent_client=False),
    )
    knowledge.insert(
        name="trial-policy",
        text_content=(
            "Trial accounts can test integrations with sample data. "
            "Production access requires a completed security review."
        ),
        metadata={"category": "onboarding"},
    )
    knowledge.insert(
        name="billing",
        text_content="Trial accounts do not need a payment method.",
        metadata={"category": "billing"},
    )
    documents = knowledge.search(
        query="Which data can trial accounts use?",
        filters={"category": "onboarding"},
        max_results=3,
    )
    if not documents:
        raise RuntimeError("No onboarding policy found. Check the indexing output.")
    for document in documents:
        print(document.content)
