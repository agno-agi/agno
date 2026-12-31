# Database checks

## 28 December 2026

### Agent, team and workflow examples

**Status:** PASS (offline)

**Description:** Run all 52 scripts twice with network access blocked. Simulate model responses and inspect saved run counts, history and structured results.

**Result:** All passed. The shared engine example checked engine identity. Server authentication, cloud permissions and remote durability remain unverified.

| Backend | Storage used for these checks |
| --- | --- |
| [dynamodb](dynamodb/TEST_LOG.md) | Moto in place of AWS DynamoDB |
| [firestore](firestore/TEST_LOG.md) | a simulated Firestore client |
| [gcs](gcs/TEST_LOG.md) | a simulated Google Cloud Storage client |
| [in_memory](in_memory/TEST_LOG.md) | Agno in-memory storage |
| [json_db](json_db/TEST_LOG.md) | JSON files in a temporary directory |
| [mongo](mongo/TEST_LOG.md) | SQLite in place of MongoDB for both sync and async runs |
| [mysql](mysql/TEST_LOG.md) | MySQL constructors and SQLite for sync and async persistence, including the blog workflow |
| [postgres](postgres/TEST_LOG.md) | PostgreSQL constructors and SQLite for sync and async persistence. The shared engine check used the PostgreSQL engine directly without opening a connection |
| [redis](redis/TEST_LOG.md) | FakeRedis |
| [singlestore](singlestore/TEST_LOG.md) | a SingleStore constructor and SQLite for persistence |
| [sqlite](sqlite/TEST_LOG.md) | temporary SQLite databases with sync and async drivers |
| [surrealdb](surrealdb/TEST_LOG.md) | embedded SurrealDB in memory |
| [valkey](valkey/TEST_LOG.md) | a Valkey constructor and SQLite for persistence |
