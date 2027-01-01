"""Each remote Source type has one reader, registered under its own type, and the type is a declared Source type."""

from agno.company.readers import _READERS, SOURCE_TYPES, RemoteReader, remote_reader, remote_readers


def test_every_registered_reader_serves_a_declared_source_type():
    assert set(_READERS) <= set(SOURCE_TYPES)
    for type in _READERS:
        reader = remote_reader(type)
        assert isinstance(reader, RemoteReader)
        assert reader.type == type
    assert [reader.type for reader in remote_readers()] == list(_READERS)


def test_local_and_website_sources_have_no_remote_reader():
    for type in ("git", "markdown", "website", None, "unknown"):
        assert remote_reader(type) is None
