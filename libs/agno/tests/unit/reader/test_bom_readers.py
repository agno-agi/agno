"""UTF-8 BOM handling in the text-based knowledge readers.

Files saved by Excel ("CSV UTF-8") and many Windows editors start with a
UTF-8 byte order mark. With the default encoding the readers must not let
the BOM leak into the first CSV header / document content, and JSON files
must parse instead of raising ``JSONDecodeError: Unexpected UTF-8 BOM``.
"""

import asyncio
import io
import json

from agno.knowledge.reader.csv_reader import CSVReader
from agno.knowledge.reader.field_labeled_csv_reader import FieldLabeledCSVReader
from agno.knowledge.reader.json_reader import JSONReader
from agno.knowledge.reader.markdown_reader import MarkdownReader
from agno.knowledge.reader.text_reader import TextReader

BOM = b"\xef\xbb\xbf"
CSV_BYTES = BOM + b"name,age\nalice,30\nbob,25\n"


def test_csv_reader_strips_bom_from_path(tmp_path):
    path = tmp_path / "people.csv"
    path.write_bytes(CSV_BYTES)

    documents = CSVReader(chunk=False).read(path)

    assert documents[0].content == "name, age\nalice, 30\nbob, 25"


def test_csv_reader_strips_bom_from_stream_and_async(tmp_path):
    path = tmp_path / "people.csv"
    path.write_bytes(CSV_BYTES)

    stream_documents = CSVReader(chunk=False).read(io.BytesIO(CSV_BYTES))
    async_documents = asyncio.run(CSVReader(chunk=False).async_read(path))
    async_stream_documents = asyncio.run(CSVReader(chunk=False).async_read(io.BytesIO(CSV_BYTES)))

    for documents in (stream_documents, async_documents, async_stream_documents):
        assert documents[0].content == "name, age\nalice, 30\nbob, 25"


def test_field_labeled_csv_reader_strips_bom(tmp_path):
    path = tmp_path / "people.csv"
    path.write_bytes(CSV_BYTES)

    documents = FieldLabeledCSVReader().read(path)
    async_documents = asyncio.run(FieldLabeledCSVReader().async_read(path))
    stream_documents = FieldLabeledCSVReader().read(io.BytesIO(CSV_BYTES))

    for docs in (documents, async_documents, stream_documents):
        assert docs[0].meta_data["headers"] == ["name", "age"]
        assert docs[0].content == "Name: alice\nAge: 30"


def test_json_reader_parses_bom_file(tmp_path):
    path = tmp_path / "data.json"
    path.write_bytes(BOM + b'[{"a": 1}]')

    documents = JSONReader(chunk=False).read(path)
    async_documents = asyncio.run(JSONReader(chunk=False).async_read(path))

    assert json.loads(documents[0].content) == {"a": 1}
    assert json.loads(async_documents[0].content) == {"a": 1}


def test_text_and_markdown_readers_strip_bom(tmp_path):
    text_path = tmp_path / "note.txt"
    text_path.write_bytes(BOM + b"hello world")
    markdown_path = tmp_path / "note.md"
    markdown_path.write_bytes(BOM + b"# Title\n\nbody")

    text_documents = TextReader(chunk=False).read(text_path)
    markdown_documents = MarkdownReader(chunk=False).read(markdown_path)
    async_text_documents = asyncio.run(TextReader(chunk=False).async_read(io.BytesIO(BOM + b"hello world")))

    assert text_documents[0].content == "hello world"
    assert markdown_documents[0].content == "# Title\n\nbody"
    assert async_text_documents[0].content == "hello world"


def test_plain_utf8_without_bom_is_unchanged(tmp_path):
    path = tmp_path / "people.csv"
    path.write_bytes(b"name,age\nalice,30\n")

    documents = CSVReader(chunk=False).read(path)

    assert documents[0].content == "name, age\nalice, 30"
