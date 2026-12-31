"""Compare the documents produced from matching CSV and JSON records."""

from io import BytesIO

from agno.knowledge.reader.json_reader import JSONReader

if __name__ == "__main__":
    from agno.knowledge.reader.csv_reader import CSVReader

    csv_data = BytesIO(b"name,team\nAlice,Platform\nBob,Product")
    json_data = BytesIO(
        b'[{"name":"Alice","team":"Platform"},{"name":"Bob","team":"Product"}]'
    )

    rows = CSVReader().read(csv_data, name="team.csv")
    records = JSONReader().read(json_data, name="team.json")
    for label, documents in [("CSV", rows), ("JSON", records)]:
        print(f"{label} — {len(documents)} chunks")
        for document in documents:
            print(document.content)
