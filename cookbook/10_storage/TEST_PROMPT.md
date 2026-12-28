# Test the storage examples

Use an isolated working directory and the demo environment. Read [the setup instructions](README.md) and each backend guide first.

1. From the repository root, run `.venvs/demo/bin/python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/10_storage --recursive`.
2. Import every module without credentials in a clean directory. Check that imports create no files or connections.
3. Run `00_quickstart/newsletter.py` twice for one issue and once for a different issue. Expect two saved runs in the first issue and one in the second. Run the in-memory, JSON and both SQLite workflow examples twice. Each should print a fresh session ID, a newsletter outline and one saved run. Check `03_databases/postgres/shared_engine.py` with a test URL. It should report one shared engine without opening a connection.
4. For offline tests, simulate model responses and external clients. Inspect saved sessions, run counts, history windows and media references. Exercise a failed upload and a failed model request. Verify that the deletion example rejects a missing opt-in.
5. For live tests, use only approved provider credentials and dedicated test databases or buckets. Confirm costs, data handling and permissions before running. Review the deletion example and its prefix before supplying `--delete-example`. Inspect remaining objects after the run.
6. Record each result in the adjacent `TEST_LOG.md`. State which services were simulated, any failed checks and what remains unverified.
