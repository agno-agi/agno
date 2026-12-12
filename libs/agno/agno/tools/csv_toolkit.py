import csv
import json
import sys
from io import StringIO
from itertools import islice
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from agno.tools import Toolkit
from agno.utils.log import log_debug, log_error, log_info, log_warning, logger


def _format_csv_row(row: List[str]) -> str:
    """Format one CSV row without its line terminator."""
    # The default terminator is required for older Pythons to quote a bare "\r".
    output = StringIO(newline="")
    csv.writer(output).writerow(row)
    return output.getvalue()[: -len("\r\n")]


class CsvTools(Toolkit):
    def __init__(
        self,
        csvs: Optional[List[Union[str, Path]]] = None,
        row_limit: Optional[int] = None,
        duckdb_connection: Optional[Any] = None,
        duckdb_kwargs: Optional[Dict[str, Any]] = None,
        enable_read_csv_file: bool = True,
        enable_list_csv_files: bool = True,
        enable_get_columns: bool = True,
        enable_query_csv_file: bool = True,
        all: bool = False,
        **kwargs,
    ):
        self.csvs: List[Path] = []
        if csvs:
            for _csv in csvs:
                if isinstance(_csv, str):
                    self.csvs.append(Path(_csv))
                elif isinstance(_csv, Path):
                    self.csvs.append(_csv)
                else:
                    raise ValueError(f"Invalid csv file: {_csv}")
        self.row_limit = row_limit
        self.duckdb_connection: Optional[Any] = duckdb_connection
        self.duckdb_kwargs: Optional[Dict[str, Any]] = duckdb_kwargs

        tools: List[Any] = []
        if all or enable_read_csv_file:
            tools.append(self.read_csv_file)
        if all or enable_list_csv_files:
            tools.append(self.list_csv_files)
        if all or enable_get_columns:
            tools.append(self.get_columns)
        if all or enable_query_csv_file:
            try:
                import duckdb  # noqa: F401

                tools.append(self.query_csv_file)
            except ImportError as e:
                log_warning(f"`duckdb` not installed. Query functionality disabled.: {str(e)}")

        super().__init__(name="csv_tools", tools=tools, **kwargs)

    def list_csv_files(self) -> str:
        """Returns a list of available csv files

        Returns:
            str: List of available csv files
        """
        return json.dumps([_csv.stem for _csv in self.csvs])

    def read_csv_file(self, csv_name: str, row_limit: Optional[int] = None) -> str:
        """Use this function to read the contents of a csv file `name` without the extension.

        Args:
            csv_name (str): The name of the csv file to read without the extension.
            row_limit (Optional[int]): The number of rows to return. None returns all rows. Defaults to None.

        Returns:
            str: The contents of the csv file if successful, otherwise returns an error message.
        """
        try:
            if csv_name not in [_csv.stem for _csv in self.csvs]:
                return f"File: {csv_name} not found, please use one of {self.list_csv_files()}"

            log_info(f"Reading file: {csv_name}")
            file_path = [_csv for _csv in self.csvs if _csv.stem == csv_name][0]

            # Read the csv file
            csv_data = []
            _row_limit = self.row_limit if row_limit is None else row_limit
            with open(str(file_path), encoding="utf-8-sig", newline="") as csvfile:
                reader = csv.DictReader(csvfile)
                if _row_limit is not None and _row_limit >= 0:
                    csv_data = list(islice(reader, min(_row_limit, sys.maxsize)))
                elif _row_limit is not None:
                    csv_data = [row for row in reader][:_row_limit]
                else:
                    csv_data = [row for row in reader]
            return json.dumps(csv_data)
        except Exception as e:
            logger.exception("Error reading csv")
            return f"Error reading csv: {e}"

    def get_columns(self, csv_name: str) -> str:
        """Use this function to get the columns of the csv file `csv_name` without the extension.

        Args:
            csv_name (str): The name of the csv file to get the columns from without the extension.

        Returns:
            str: The columns of the csv file if successful, otherwise returns an error message.
        """
        try:
            if csv_name not in [_csv.stem for _csv in self.csvs]:
                return f"File: {csv_name} not found, please use one of {self.list_csv_files()}"

            log_info(f"Reading columns from file: {csv_name}")
            file_path = [_csv for _csv in self.csvs if _csv.stem == csv_name][0]

            # Get the columns of the csv file
            with open(str(file_path), encoding="utf-8-sig", newline="") as csvfile:
                reader = csv.DictReader(csvfile)
                columns = reader.fieldnames

            return json.dumps(columns)
        except Exception as e:
            logger.exception("Error getting columns")
            return f"Error getting columns: {e}"

    @staticmethod
    def _lock_down_connection(con: Any) -> None:
        """Sandbox a DuckDB connection before running caller-controlled SQL.

        The allowlisted CSV is already materialized into a table before this is
        called, so the query itself needs neither filesystem nor network access.
        Disabling external access blocks DuckDB's file-I/O primitives
        (``read_text``, ``read_blob``, ``read_csv``, ``COPY ... TO``, ``ATTACH``,
        ``INSTALL``/``LOAD`` extensions, ...) that would otherwise let a query
        read or write local files outside the configured ``csvs`` allowlist.

        ``enable_external_access`` cannot be re-enabled while the database is
        running, so a query cannot turn it back on.
        """
        # Essential protection — must succeed; if it raises, the caller's outer
        # try/except returns an error and the untrusted SQL is never executed.
        con.execute("SET enable_external_access=false")
        try:
            # Defense in depth: freeze configuration so the query cannot use SET
            # to weaken the sandbox. Not supported on very old DuckDB builds.
            con.execute("SET lock_configuration=true")
        except Exception as e:
            log_debug(f"Could not lock DuckDB configuration: {e}")

    def query_csv_file(self, csv_name: str, sql_query: str) -> str:
        """Use this function to run a SQL query on csv file `csv_name` without the extension.
        The Table name is the name of the csv file without the extension.
        The SQL Query should be a valid DuckDB SQL query.
        Always wrap column names with double quotes if they contain spaces or special characters
        Remember to escape the quotes in th e JSON string (use \")
        Use single quotes for string values

        For safety this runs against the selected CSV only: DuckDB external
        filesystem/network access is disabled before the query executes, so
        file-I/O primitives (read_text, COPY ... TO, ATTACH, ...) cannot reach
        paths outside the configured ``csvs`` allowlist. If you pass your own
        ``duckdb_connection``, external access is disabled on it for the query;
        use a dedicated connection if it also serves other external-access work.

        Args:
            csv_name (str): The name of the csv file to query
            sql_query (str): The SQL Query to run on the csv file.

        Returns:
            str: The query results as CSV if successful, otherwise returns an error message.
        """
        try:
            import duckdb

            if csv_name not in [_csv.stem for _csv in self.csvs]:
                return f"File: {csv_name} not found, please use one of {self.list_csv_files()}"

            # Load the csv file into duckdb
            log_info(f"Loading csv file: {csv_name}")
            file_path = [_csv for _csv in self.csvs if _csv.stem == csv_name][0]

            # Create duckdb connection
            con = self.duckdb_connection
            if not self.duckdb_connection:
                con = duckdb.connect(**(self.duckdb_kwargs or {}))
            if con is None:
                log_error("Error connecting to DuckDB")
                return "Error connecting to DuckDB, please check the connection."

            # Create a table from the csv file
            # Quote the table name so stems with hyphens or special characters are valid identifiers
            # Bind the file path as a parameter so it can't break out of the SQL statement
            table_name = csv_name.replace('"', '""')
            con.execute(
                f'CREATE TABLE "{table_name}" AS SELECT * FROM read_csv(?, ignore_errors=false, auto_detect=true)',
                [str(file_path)],
            )

            # -*- Lock the connection down before running caller-controlled SQL.
            # The allowlisted CSV is now materialized into the table above, so the
            # query needs no filesystem/network access. This prevents DuckDB file-I/O
            # primitives (read_text/COPY/ATTACH/...) from reaching paths outside `csvs`.
            self._lock_down_connection(con)

            # -*- Format the SQL Query
            # Remove backticks
            formatted_sql = sql_query.replace("`", "")
            # If there are multiple statements, only run the first one
            formatted_sql = formatted_sql.split(";")[0]
            # -*- Run the SQL Query
            log_info(f"Running query: {formatted_sql}")
            query_result = con.sql(formatted_sql)
            result_output = "No output"
            if query_result is not None:
                try:
                    results_as_python_objects = query_result.fetchall()
                    rows = [query_result.columns]
                    rows.extend([str(value) for value in row] for row in results_as_python_objects)
                    result_output = "\n".join(_format_csv_row(row) for row in rows)
                except AttributeError:
                    result_output = str(query_result)

            log_debug(f"Query result: {result_output}")
            return result_output
        except Exception as e:
            logger.exception("Error querying csv")
            return f"Error querying csv: {e}"
