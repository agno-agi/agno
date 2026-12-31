# Edit a profile and reopen it

Run these examples from the repository root with `agno` and `sqlalchemy` installed.
The default commands work offline.

## Replace a name and remove a hobby

```bash
python cookbook/14_memory/00_quickstart/edit_profile.py
```

[edit_profile.py](edit_profile.py) creates two memories for Jane, replaces one by ID
and deletes the other. Compare the two `Before` lines with the single `After` line.
The in-memory database disappears when the script exits.

## Check what persists

[Save and read back one preference](reopen_profile.py) writes a basketball habit for a fresh sample user. It opens a second database adapter and looks up the same user and memory IDs. The default uses `tmp/weekend_profile.db` and needs no model key. Each run leaves its record in the database.

```bash
python cookbook/14_memory/00_quickstart/reopen_profile.py
```

Look for the profile ID and `Read back The user plays basketball on weekends.` Add `--ask` to send the stored preference to OpenAI for a suggestion. This optional step needs `OPENAI_API_KEY`, can incur charges and stores an agent session.

To try another backend, install the driver in your environment and set the matching variable to a **dedicated writable demo database**. The script creates records and can create database objects. Keep credentials out of the script.

| Backend | Driver packages | Connection variable | Where records go |
| --- | --- | --- | --- |
| PostgreSQL | `sqlalchemy`, `psycopg[binary]` | `MEMORY_POSTGRES_URL` with `postgresql+psycopg://` | Schema `cookbook_memory` |
| MongoDB | `pymongo` | `MEMORY_MONGODB_URL` with `mongodb://` | Database `cookbook_memory` |
| Redis | `redis` | `MEMORY_REDIS_URL` with `redis://` | Key prefix `cookbook_memory` on a single node |

Run just the command for the backend you configured. Redis retention depends on your server settings.

```bash
python cookbook/14_memory/00_quickstart/reopen_profile.py --backend postgres
python cookbook/14_memory/00_quickstart/reopen_profile.py --backend mongodb
python cookbook/14_memory/00_quickstart/reopen_profile.py --backend redis
```
