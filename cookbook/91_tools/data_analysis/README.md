# Data analysis

Compare DuckDB, Pandas and SQL or chart a small dataset. Run the examples from the repository root.

## Compare a CSV answer with SQL

Install `openai` and `duckdb`, then set `OPENAI_API_KEY`. The agent makes paid requests and sees a four-row fictional movie dataset. The [CSV example](csv_tools.py) uses a temporary file.

```shell
python cookbook/91_tools/data_analysis/csv_tools.py
```

The agent can list the file, inspect its columns and read the rows. Setting `enable_query_csv_file=False` keeps SQL out of its tool list. The script calls `query_csv_file` directly with a fixed query so you can check the answer. Look for Night Map followed by Paper Moonlight. Change the 8.0 score to 8.4 and try again.

## Plot local data

Install `matplotlib`. This example writes a PNG without calling a model.

### [Plot quarterly sales](visualization_tools.py)

Create a chart from four sample values without a model or API key. The command prints an absolute path to sales.png in a new sales- directory under the working directory. Add --line to plot the same values as a trend. Each run keeps a separate folder.

```bash
python cookbook/91_tools/data_analysis/visualization_tools.py
```

## Compare three ways to query data

Use an activated environment from the repository root. Install `agno openai`, set `OPENAI_API_KEY` and choose one example. The tools use sample data locally. The agent sends prompts and tool results to OpenAI and can incur charges.

Install the package for the script you choose. Each example starts fresh. Only the sample operation is available to the model. Use read-only roles and separately controlled permissions when connecting to real data.

| Example | Extra package | What to check |
| --- | --- | --- |
| [DuckDB](duckdb_tools.py) | `duckdb` | Three movie ratings average 8.5. Change a rating in the in-memory table. |
| [pandas](pandas_tools.py) | `pandas` | Look for 31,980 cents on Jan 5. Change a quantity and rerun. |
| [SQL](sql_tools.py) | `sqlalchemy` | The agent can inspect the temporary SQLite schema and request two sample rows. Night Map is 40 pages longer. |

```bash
python cookbook/91_tools/data_analysis/duckdb_tools.py
python cookbook/91_tools/data_analysis/pandas_tools.py
python cookbook/91_tools/data_analysis/sql_tools.py
```
