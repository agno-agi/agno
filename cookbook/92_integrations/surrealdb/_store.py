"""Keep the sample database open for one script and close it on exit."""

from contextlib import contextmanager


@contextmanager
def memory_store(*, server: bool = False):
    from agno.db.surrealdb import SurrealDb
    from surrealdb import Surreal

    url = "ws://127.0.0.1:8000" if server else "mem://"
    credentials = {"username": "root", "password": "root"} if server else {}
    with Surreal(url) as client:
        if server:
            client.signin(credentials)
        client.use("agno", "memories")
        yield SurrealDb(
            client=client,
            db_url=url,
            db_creds=credentials,
            db_ns="agno",
            db_db="memories",
        )
