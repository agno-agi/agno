"""Use a local vLLM pooling model or connect to a running server."""

if __name__ == "__main__":
    from argparse import ArgumentParser

    from agno.knowledge.embedder.vllm import VLLMEmbedder

    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--server", action="store_true", help="Use a local server on port 8000."
    )
    args = parser.parse_args()
    model_id = "sentence-transformers/all-MiniLM-L6-v2"
    if args.server:
        embedder = VLLMEmbedder(
            id=model_id, dimensions=384, base_url="http://localhost:8000/v1"
        )
    else:
        from vllm import LLM

        client = LLM(
            model=model_id, runner="pooling", enforce_eager=True, max_model_len=256
        )
        embedder = VLLMEmbedder(id=model_id, dimensions=384, vllm_client=client)
    embedding = embedder.get_embedding("The quick brown fox jumps over the lazy dog.")
    if not embedding:
        raise RuntimeError("The model returned an empty embedding.")
    print("First five values", embedding[:5])
    print("Dimensions", len(embedding))
