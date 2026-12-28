"""Every AgentOS route that takes a person's id in its path takes it as the rest of the path.

A user id can be shaped like a web address (``https://id.example/users/bob``). The client
percent-encodes it, the server decodes ``%2F`` before it picks a route, and a ``{user_id}``
parameter matches one path segment only, so the request is answered 404 before any handler runs.
``{user_id:path}`` takes the slashes. A learning id can embed a user id, so it is covered too.
"""

import ast
import re
from pathlib import Path

import agno.os

# Path parameters that hold a person's id, or an id built from one.
PERSON_ID_PARAMS = {"user_id", "subject", "principal", "principal_id", "owner", "owner_id", "learning_id"}
ROUTE_METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "api_route", "websocket"}


def _route_paths():
    """Every path given to a route decorator under agno/os, read from the source so that a
    decorator written across several lines is seen too."""
    root = Path(agno.os.__file__).parent
    for file in sorted(root.rglob("*.py")):
        for node in ast.walk(ast.parse(file.read_text())):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            if node.func.attr not in ROUTE_METHODS or not node.args:
                continue
            first = node.args[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str) and first.value.startswith("/"):
                yield f"{file.relative_to(root)}:{node.lineno}", first.value


def test_the_scan_sees_the_routes():
    paths = {path for _, path in _route_paths()}
    assert "/learnings/users/{user_id:path}" in paths  # a decorator written across several lines
    assert "/subjects/{subject:path}/roles" in paths
    assert "/{user_id:path}" in paths
    assert len(paths) > 100


def test_a_person_id_in_a_route_path_takes_slashes():
    single_segment = [
        f"{where} {path}"
        for where, path in _route_paths()
        for name, converter in re.findall(r"\{(\w+)(?::(\w+))?\}", path)
        if name in PERSON_ID_PARAMS and converter != "path"
    ]
    assert single_segment == [], "use {name:path} so an id that holds slashes reaches the handler"
