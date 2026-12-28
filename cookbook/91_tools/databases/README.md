# Databases

Inspect schema metadata in PostgreSQL, Redshift, BigQuery or Neo4j. Run the examples from the repository root.

## Inspect a database

Run from the repository root with Agno installed. The database examples send schema metadata to a model and can incur charges. Use small test databases and read-only accounts.

- For BigQuery, install `google-cloud-bigquery google-genai`, configure Application Default Credentials and enable BigQuery and Vertex AI. Set `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION` for Vertex AI and `BIGQUERY_DATASET` to the dataset ID.
- For Neo4j, install `neo4j openai`. Set `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD` and `OPENAI_API_KEY`. Set `NEO4J_DATABASE` if the database name differs from `neo4j`.

### [List PostgreSQL tables or describe one](postgres_tools.py)

Install `openai "psycopg[binary]"`. Set `OPENAI_API_KEY`, `PGHOST`, `PGDATABASE` and `PGUSER`. Configure libpq authentication and set `PGPORT` if needed. List names in `public` or choose a table to inspect columns, types and nullability. Replace the sample names below. Use a simple lowercase schema name.

```bash
python cookbook/91_tools/databases/postgres_tools.py
python cookbook/91_tools/databases/postgres_tools.py --schema reports --table orders
```

### [Describe an Amazon Redshift table](redshift_tools.py)

Install `openai redshift-connector`. Set `OPENAI_API_KEY`, `REDSHIFT_HOST` and `REDSHIFT_DATABASE`. Use `REDSHIFT_USER` and `REDSHIFT_PASSWORD` for password authentication. For `--iam`, configure AWS credentials and `AWS_REGION`. For a provisioned cluster also set `REDSHIFT_CLUSTER_IDENTIFIER` and `REDSHIFT_DB_USER`. Omit the cluster identifier for Serverless. Replace `orders` with a visible table and `reports` with your schema. The default schema is `public`.

```bash
python cookbook/91_tools/databases/redshift_tools.py orders
python cookbook/91_tools/databases/redshift_tools.py orders --schema reports --iam
```

Both scripts give the model one fixed metadata lookup with no input arguments. They send the results to OpenAI. Only use metadata you can share and grant the database user read-only access.

### [Explore BigQuery table metadata](google_bigquery_tools.py)

Use Gemini on Vertex AI to list tables and inspect one table’s column names. Try a small dataset you can share with Vertex AI. The agent can list tables and describe a table. It cannot issue a SQL query through this toolkit.

```bash
python cookbook/91_tools/databases/google_bigquery_tools.py
```

### [Inspect a Neo4j graph](neo4j_tools.py)

Use schema information to explain one relationship in a graph. Try a test graph with two connected labels. The agent exposes only get_schema and sends the schema to OpenAI.

```bash
python cookbook/91_tools/databases/neo4j_tools.py
```
