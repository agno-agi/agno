from unittest.mock import MagicMock, patch


def test_voyageai_embedder_passes_base_url_to_client():
    """Regression for #12179: base_url must be forwarded to both sync and async
    Voyage clients instead of being silently dropped.
    """
    from agno.knowledge.embedder.voyageai import VoyageAIEmbedder

    url = "https://gateway.example.invalid/v1"
    embedder = VoyageAIEmbedder(api_key="test-key", base_url=url)

    with patch("agno.knowledge.embedder.voyageai.VoyageClient") as sync_cls, patch(
        "agno.knowledge.embedder.voyageai.AsyncVoyageClient"
    ) as async_cls:
        sync_cls.return_value = MagicMock()
        async_cls.return_value = MagicMock()
        _ = embedder.client
        _ = embedder.aclient

    sync_kwargs = sync_cls.call_args.kwargs
    async_kwargs = async_cls.call_args.kwargs
    assert sync_kwargs["base_url"] == url
    assert async_kwargs["base_url"] == url
    assert sync_kwargs["api_key"] == "test-key"
    assert async_kwargs["api_key"] == "test-key"


def test_voyageai_embedder_omits_base_url_when_not_set():
    """When no base_url is supplied the SDK must still pick its own default,
    so the agno wrapper must not pass a base_url kwarg at all.
    """
    from agno.knowledge.embedder.voyageai import VoyageAIEmbedder

    embedder = VoyageAIEmbedder(api_key="test-key")

    with patch("agno.knowledge.embedder.voyageai.VoyageClient") as sync_cls, patch(
        "agno.knowledge.embedder.voyageai.AsyncVoyageClient"
    ) as async_cls:
        sync_cls.return_value = MagicMock()
        async_cls.return_value = MagicMock()
        _ = embedder.client
        _ = embedder.aclient

    assert "base_url" not in sync_cls.call_args.kwargs
    assert "base_url" not in async_cls.call_args.kwargs


def test_voyageai_embedder_client_params_override_base_url():
    """client_params has the last word, matching the existing ordering for
    other kwargs.
    """
    from agno.knowledge.embedder.voyageai import VoyageAIEmbedder

    embedder = VoyageAIEmbedder(
        api_key="test-key",
        base_url="https://gateway.example.invalid/v1",
        client_params={"base_url": "https://override.example.invalid/v1"},
    )

    with patch("agno.knowledge.embedder.voyageai.VoyageClient") as sync_cls:
        sync_cls.return_value = MagicMock()
        _ = embedder.client

    assert sync_cls.call_args.kwargs["base_url"] == "https://override.example.invalid/v1"
