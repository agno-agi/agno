from unittest.mock import Mock

import pytest

pytest.importorskip("voyageai")

from agno.knowledge.embedder import voyageai


@pytest.mark.parametrize(
    ("client_property", "constructor"),
    [("client", "VoyageClient"), ("aclient", "AsyncVoyageClient")],
)
@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ({}, {}),
        ({"base_url": "https://gateway.example/v1"}, {"base_url": "https://gateway.example/v1"}),
        ({"base_url": "https://gateway.example/v1/embeddings/"}, {"base_url": "https://gateway.example/v1"}),
        (
            {"base_url": "https://gateway.example/v1", "client_params": {"base_url": "https://override.example/v1"}},
            {"base_url": "https://override.example/v1"},
        ),
    ],
)
def test_client_base_url(monkeypatch, client_property, constructor, options, expected):
    factory = Mock()
    monkeypatch.setattr(voyageai, constructor, factory)
    embedder = voyageai.VoyageAIEmbedder(api_key="test-key", **options)

    assert getattr(embedder, client_property) is factory.return_value
    factory.assert_called_once_with(api_key="test-key", **expected)
