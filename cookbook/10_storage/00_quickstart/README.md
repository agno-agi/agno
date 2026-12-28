# Resume a newsletter

[newsletter.py](newsletter.py) stores the topic list in workflow session state. The issue name is the session ID. Run from the repository root with the [demo environment](../README.md) or an environment with Agno and SQLAlchemy.

```bash
.venvs/demo/bin/python cookbook/10_storage/00_quickstart/newsletter.py
.venvs/demo/bin/python cookbook/10_storage/00_quickstart/newsletter.py "Pool opens on Saturday"
.venvs/demo/bin/python cookbook/10_storage/00_quickstart/newsletter.py "School concert" --issue friday
```

With a fresh `tmp/storage/newsletter.db`, the first command starts Monday's list with the library's Sunday hours. The second adds the pool opening. Friday starts its own list with one saved run. Repeat the first command to see both Monday topics again. The saved run count goes up even when the topic is already on the list.

Use a new issue name to start another list. Next, see how [sessions](../01_sessions/) separate conversations for different users.
