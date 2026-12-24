"""Keep a quoted multiline field in one CSV row and trace it back to the source."""

from io import StringIO

if __name__ == "__main__":
    from agno.knowledge.chunking.row import RowChunking
    from agno.knowledge.reader.csv_reader import CSVReader

    menu = StringIO(
        "drink,notes\n"
        'Latte,"Steamed milk,\nthin foam"\n'
        "Espresso,Small concentrated shot\n"
    )
    reader = CSVReader(chunking_strategy=RowChunking(skip_header=True))
    for chunk in reader.read(menu, name="Menu"):
        print(f"{chunk.name} row {chunk.meta_data['row_number']}: {chunk.content}")
